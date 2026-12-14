#!/usr/bin/env bash
set -euo pipefail

infra_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec 9>"$infra_dir/watch-hello.lock"
flock -n 9 || exit 0

container=qnx-pilot-toolchain
results=/work/experiments/e01-hello-qemu
deadline=$(date -u -d '2026-12-15 19:00:00Z' +%s)

while (( $(date +%s) < deadline )); do
    if docker exec "$container" test -s "$results/metrics.json" 2>/dev/null; then
        exit 0
    fi
    if docker exec "$container" bash -c '
        source /work/infra/qnx-env.sh &&
        [[ -x "$QNX_HOST/usr/bin/qcc" && -x "$QNX_HOST/usr/bin/mkifs" ]]
    ' >/dev/null 2>&1; then
        printf '%(%FT%TZ)T Starting QNX hello smoke\n' -1
        if docker exec -e QNX_KEEP_SMOKE_IFS=1 "$container" bash /work/infra/smoke-hello.sh; then
            exit 0
        fi
        sleep 30
    else
        sleep 5
    fi
done
echo 'QNX hello watch reached the contest deadline.'
