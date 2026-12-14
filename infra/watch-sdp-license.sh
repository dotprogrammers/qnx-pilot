#!/usr/bin/env bash
# Run on the build host. Inspect file metadata only.
set -euo pipefail

infra_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec 9>"$infra_dir/watch-sdp-license.lock"
flock -n 9 || exit 0
license_dir=/opt/qnx/home/.qnx/license
destination=/opt/qnx/qnx800
container=qnx-pilot-toolchain
deadline=$(date -u -d '2026-12-15 19:00:00Z' +%s)
attempted=

while (( $(date +%s) < deadline )); do
    if [[ -s "$destination/qnxsdp-env.sh" && -s "$destination/images/qemu/unpack_qemu_image.sh" ]]; then
        echo 'SDP and Quick Start image already present.'
        exit 0
    fi
    if [[ -d "$license_dir" ]]; then
        metadata=$(find "$license_dir" -type f -size +0c -printf '%p %s %T@\n' | sort)
        if [[ -n "$metadata" && "$metadata" != "$attempted" ]]; then
            attempted=$metadata
            printf '%(%FT%TZ)T License files detected. Starting SDP install.\n' -1
            if docker exec "$container" bash -c '
                set -eu
                umask 077
                options=$(mktemp "$HOME/.qsc-empty-options.XXXXXXXX")
                trap '\''rm -f -- "$options"'\'' EXIT
                bash /work/infra/install-sdp.sh "$options"
            '; then
                printf '%(%FT%TZ)T SDP and Quick Start image installed.\n' -1
                exit 0
            else
                printf '%(%FT%TZ)T SDP install failed with exit %d. Waiting for a change in license files.\n' -1 "$?" >&2
            fi
        fi
    fi
    sleep 5
done
echo 'License watcher reached the contest deadline.'
