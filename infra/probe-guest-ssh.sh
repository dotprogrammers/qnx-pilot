#!/usr/bin/env bash
# Run as root on the build host. SSH is forwarded only inside the toolchain container.
set -euo pipefail

variant=${1:-}
case "$variant" in
    quickstart) guest_users=(qnxuser root); port=2224 ;;
    ifs) guest_users=(qnxuser); port=2225 ;;
    *) echo "Usage: $0 quickstart|ifs" >&2; exit 2 ;;
esac

container=qnx-pilot-toolchain
state=/opt/qnx/home/.pilot-guest
docker exec "$container" bash -c 'source /work/infra/qnx-env.sh && command -v qcc mkifs >/dev/null'
install -d -m 0700 -o 10001 -g 10001 "$state"
exec 9>"$state/$variant.lock"
flock -n 9 || exit 1
exec 8>"$state/keys.lock"
flock 8
if [[ ! -f "$state/client_key" ]]; then
    ssh-keygen -q -t ed25519 -N '' -f "$state/client_key"
    chown 10001:10001 "$state/client_key" "$state/client_key.pub"
fi
flock -u 8
if [[ "$variant" == ifs ]]; then
    if [[ ! -f "$state/host_key" ]]; then
        ssh-keygen -q -t ed25519 -N '' -f "$state/host_key"
        chown 10001:10001 "$state/host_key" "$state/host_key.pub"
    fi
    docker exec "$container" bash /work/infra/build-guest-ssh-ifs.sh "$state"
fi
results=$(mktemp -d "$state/$variant.XXXXXXXX")
chown 10001:10001 "$results"
stop_probe_vm() {
    docker exec "$container" bash -c '
        if [[ -s "$1/qemu.pid" ]]; then
            read -r pid < "$1/qemu.pid"
            if grep -zFqx -- "$1/qemu.pid" "/proc/$pid/cmdline" 2>/dev/null; then kill "$pid"; fi
        fi
    ' bash "$results" >/dev/null 2>&1 || true
}
trap stop_probe_vm EXIT
namespace_pid=$(docker inspect -f '{{.State.Pid}}' "$container")

docker exec -i "$container" bash -s -- "$variant" "$results" "$port" "${QNX_PROBE_RESTRICT:-on}" <<'GUEST_BOOT'
set -eo pipefail
variant=$1 results=$2 port=$3 restriction=$4
[[ "$restriction" == on || "$restriction" == off ]]
source /work/infra/qnx-env.sh
set -u
case "$variant" in
    quickstart)
        cd "$QNX_SDP_DIR/images/qemu/qemu"
        test -s output/ifs.bin && test -s output/disk-qemu.vmdk || {
            echo 'The Quick Start package has not been unpacked.' >&2
            exit 1
        }
        sectors=$(awk '$1=="RW" && $3=="FLAT" {print $2; exit}' output/disk-qemu.vmdk)
        if [[ ! $sectors =~ ^[0-9]+$ ]] || (( $(stat -c %s output/disk-qemu) < sectors * 512 )); then
            echo 'The Quick Start VMDK flat extent is incomplete. Wait for the package to finish unpacking.' >&2
            exit 1
        fi
        qemu-img info --output=json output/disk-qemu.vmdk > "$results/disk-info.json"
        disk="$PWD/output/disk-qemu.vmdk"
        format=vmdk
        if [[ -s "$HOME/.pilot-guest/quickstart.qcow2" ]]; then
            disk="$HOME/.pilot-guest/quickstart.qcow2"
            format=qcow2
        fi
        machine=(-kernel "$PWD/output/ifs.bin" -drive "file=$disk,format=$format,if=ide" -snapshot)
        nic=virtio-net-pci
        ;;
    ifs)
        test -s "$HOME/.pilot-guest/pilot-ssh.ifs"
        machine=(-kernel "$HOME/.pilot-guest/pilot-ssh.ifs")
        nic=virtio-net-pci,disable-modern=on,vectors=0
        ;;
esac
cd "$results"
printf '#include <stdio.h>\nint main(void) { return puts("QNX_PILOT_DEPLOY_RUN") < 0; }\n' > deploy-probe.c
qcc -Vgcc_ntox86_64 -o deploy-probe deploy-probe.c
qemu-system-x86_64 -daemonize -accel tcg -cpu max -smp 1 -m 4G \
    -display none -monitor none -pidfile "$results/qemu.pid" \
    -serial "file:$results/serial.txt" "${machine[@]}" \
    -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \
    -netdev "user,id=net0,restrict=$restriction,hostfwd=tcp:127.0.0.1:$port-10.0.2.15:22" \
    -object "filter-dump,id=nettrace,netdev=net0,file=$results/guest-network.pcap" \
    -device "$nic,netdev=net0,mac=52:54:00:91:01:ea"
GUEST_BOOT

printf 'Guest probe evidence: %s\n' "$results"
for attempt in {1..40}; do
    if [[ "$variant" == ifs ]] && grep -aq 'QNX_PILOT_GUEST_INIT_FAILED' "$results/serial.txt"; then
        echo "Custom guest initialization failed. Inspect $results/serial.txt." >&2
        exit 1
    fi
    if timeout 3 nsenter --net="/proc/$namespace_pid/ns/net" -- ssh-keyscan -T 2 -t ed25519,rsa -p "$port" 127.0.0.1 > "$results/known_hosts" 2>/dev/null && [[ -s "$results/known_hosts" ]]; then
        break
    fi
    sleep 1
done
if [[ ! -s "$results/known_hosts" ]]; then
    echo 'The forwarded guest did not offer an SSH host key.' >&2
    exit 1
fi
if [[ "$variant" == ifs ]]; then
    read -r host_type host_material _ < "$state/host_key.pub"
    if ! awk -v type="$host_type" -v key="$host_material" '$2 == type && $3 == key { found=1 } END { exit !found }' "$results/known_hosts"; then
        echo 'The forwarded SSH host key differs from the custom IFS host key.' >&2
        exit 1
    fi
    printf '[127.0.0.1]:%s %s %s\n' "$port" "$host_type" "$host_material" > "$results/known_hosts"
fi
printf 'Guest SSH daemon answered on container loopback:%s\n' "$port"
for guest_user in "${guest_users[@]}"; do
    if nsenter --net="/proc/$namespace_pid/ns/net" -- ssh -T -v \
        -o BatchMode=yes -o ConnectTimeout=4 -o IdentitiesOnly=yes \
        -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$results/known_hosts" \
        -o GlobalKnownHostsFile=/dev/null -i "$state/client_key" -p "$port" \
        "$guest_user@127.0.0.1" \
        'set -e; uname -s -r; dir=$(mktemp -d /tmp/pilot-probe.XXXXXXXX); trap '\''rm -f "$dir/probe"; rmdir "$dir"'\'' EXIT; cat > "$dir/probe"; chmod 0700 "$dir/probe"; "$dir/probe"' \
        < "$results/deploy-probe" > "$results/$guest_user.stdout.txt" 2> "$results/$guest_user.ssh.txt" &&
        grep -Eq '^QNX 8\.0([.][[:digit:]]+)?$' "$results/$guest_user.stdout.txt" &&
        grep -Fxq 'QNX_PILOT_DEPLOY_RUN' "$results/$guest_user.stdout.txt"; then
        printf 'Verified guest login: %s (public key)\n' "$guest_user"
        cat "$results/$guest_user.stdout.txt"
        exit 0
    fi
    awk '/Authentications that can continue:|Permission denied/ { print }' "$results/$guest_user.ssh.txt"
done
echo 'No candidate login completed the key-authenticated QNX deploy/run probe.' >&2
exit 1
