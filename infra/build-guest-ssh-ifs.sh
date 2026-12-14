#!/usr/bin/env bash
# Run inside the toolchain container with a dedicated guest host key and client public key.
set -eo pipefail
infra_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
state=${1:?Supply a directory containing host_key and client_key.pub}
source "$infra_dir/qnx-env.sh"
set -u
umask 077
test -s "$state/host_key"
test -s "$state/client_key.pub"

temporary=$(mktemp -d "$state/build.XXXXXXXX")
trap 'rm -r -- "$temporary"' EXIT
buildfile="$temporary/guest.build"
cat "$infra_dir/guest-ssh.build" > "$buildfile"
{
    printf '[uid=0 gid=0 perms=0755] /proc/boot/start-guest-ssh=%s/start-guest-ssh.sh\n' "$infra_dir"
    printf '[uid=0 gid=0 perms=0600] /etc/ssh/ssh_host_ed25519_key=%s/host_key\n' "$state"
    printf '[uid=1000 gid=1000 perms=0600] /home/qnxuser/.ssh/authorized_keys=%s/client_key.pub\n' "$state"
    for helper in sshd-session sshd-auth; do
        path="$QNX_TARGET/x86_64/usr/libexec/$helper"
        if [[ -f "$path" ]]; then
            printf '[uid=0 gid=0 perms=0755] /usr/libexec/%s=%s\n' "$helper" "$path"
        fi
    done
} >> "$buildfile"
mkifs -v "$buildfile" "$temporary/pilot-ssh.ifs" > "$state/ifs-build.txt" 2>&1
mv -- "$temporary/pilot-ssh.ifs" "$state/pilot-ssh.ifs"
