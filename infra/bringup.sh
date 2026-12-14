#!/usr/bin/env bash
set -euo pipefail

if [[ $(id -u) != 0 || $(uname -m) != x86_64 ]]; then
    echo "Run this script as root on the x86_64 Docker build host." >&2
    exit 1
fi

infra_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
workspace=$(dirname -- "$infra_dir")
qnx_root=/opt/qnx
image=qnx-pilot-toolchain:ubuntu24.04
container=qnx-pilot-toolchain
label=org.qnx-pilot.toolchain
container_uid=10001
access_file="$infra_dir/novnc-access.txt"

exec 9>"$infra_dir/bringup.lock"
flock 9

install -d -m 0755 -o "$container_uid" -g "$container_uid" \
    "$qnx_root" "$qnx_root/downloads"
install -d -m 0700 -o "$container_uid" -g "$container_uid" "$qnx_root/home"
install -d -m 0700 -o "$container_uid" -g "$container_uid" \
    "$workspace/.qnx-pilot" "$workspace/.qnx-pilot/artifacts" "$workspace/.qnx-pilot/vm"

if ! docker image inspect "$image" >/dev/null 2>&1; then
    docker build --pull --tag "$image" - < "$infra_dir/Dockerfile"
fi

if [[ ! -f "$access_file" ]]; then
    (
        umask 077
        new_access_file=$(mktemp "$infra_dir/.novnc-access.XXXXXX")
        trap 'rm -f -- "$new_access_file"' EXIT
        head -c 6 /dev/urandom | base64 > "$new_access_file"
        chown "$container_uid:$container_uid" "$new_access_file"
        mv -- "$new_access_file" "$access_file"
    )
fi

if docker container inspect "$container" >/dev/null 2>&1; then
    if [[ $(docker inspect -f '{{index .Config.Labels "org.qnx-pilot.toolchain"}}' "$container") != 1 ]]; then
        echo "Container $container has an unexpected owner label." >&2
        exit 1
    fi
    if [[ $(docker inspect -f '{{.State.Running}}' "$container") != true ]]; then
        docker rm "$container" >/dev/null
    fi
fi

if ! docker container inspect "$container" >/dev/null 2>&1; then
    docker run -d --init --name "$container" --label "$label=1" \
        --security-opt no-new-privileges --cap-drop ALL \
        --publish 127.0.0.1:6080:6080 \
        --mount "type=bind,src=$qnx_root,dst=$qnx_root" \
        --mount "type=bind,src=$workspace,dst=/work" \
        "$image" bash /work/infra/novnc.sh >/dev/null
fi

desktop_url=http://127.0.0.1:6080/vnc.html
for attempt in {1..30}; do
    if curl --noproxy '*' --fail --silent --max-time 1 "$desktop_url" >/dev/null; then
        printf 'QNX setup desktop: %s (forward port 6080 over SSH)\n' "$desktop_url"
        printf 'VNC access file on the build host: %s\n' "$access_file"
        exit 0
    fi
    sleep 1
done
docker logs --tail 20 "$container" >&2
exit 1
