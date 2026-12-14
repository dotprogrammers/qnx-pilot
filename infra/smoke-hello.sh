#!/usr/bin/env bash
set -eo pipefail

results_dir=${1:-/work/experiments/e01-hello-qemu}
infra_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$infra_dir/qnx-env.sh"
set -u

mkdir -p -- "$results_dir/logs"
results_dir=$(cd -- "$results_dir" && pwd)
exec 9>"$results_dir/.smoke.lock"
flock 9
rm -f -- "$results_dir/metrics.json" "$results_dir/logs/serial.txt" "$results_dir/logs/qemu.txt" \
    "$results_dir/logs/versions.txt" "$results_dir/hello.ifs"

build_dir=$(mktemp -d)
qemu_pid=
cleanup() {
    if [[ -n "$qemu_pid" ]]; then
        kill "$qemu_pid" 2>/dev/null || true
        wait "$qemu_pid" 2>/dev/null || true
    fi
    rm -rf -- "$build_dir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

cd "$build_dir"
cat > hello.c <<'SRC'
#include <stdio.h>
#include <sys/utsname.h>

#if !defined(__QNXNTO__) || !defined(__x86_64__)
#error This smoke test must be built for QNX x86-64.
#endif

int main(void)
{
    struct utsname info;
    if (uname(&info) == -1) {
        perror("uname");
        return 1;
    }

    printf("QNX_PILOT_HELLO sysname=%s release=%s arch=x86_64 machine=%s build=%s\n",
           info.sysname, info.release, info.machine, info.version);
    return fflush(stdout) == 0 ? 0 : 1;
}
SRC
cat > hello.build <<BUILD
[virtual=x86_64,multiboot] boot = {
    startup-x86 -D8250
    procnto-smp-instr
}
[+script] init = {
    procmgr_symlink /proc/boot/ldqnx-64.so.2 /usr/lib/ldqnx-64.so.2
    /proc/boot/hello
}
ldqnx-64.so.2
[autoso=add]
hello=$build_dir/hello
BUILD

{
    qcc -Vgcc_ntox86_64 --version
    qemu-system-x86_64 --version
} > "$results_dir/logs/versions.txt" 2>&1
{
    qcc -Vgcc_ntox86_64 -Wall -Wextra -o hello hello.c
    file hello
    mkifs -v hello.build hello.ifs
} > "$results_dir/logs/build.txt" 2>&1

serial_log="$results_dir/logs/serial.txt"
: > "$serial_log"
started_ns=$(python3 -c 'from time import monotonic_ns; print(monotonic_ns())')
qemu-system-x86_64 -accel tcg -cpu max -smp 1 -m 256M \
    -display none -monitor none -nic none -no-reboot \
    -kernel hello.ifs -serial "file:$serial_log" \
    > "$results_dir/logs/qemu.txt" 2>&1 &
qemu_pid=$!
deadline=$((SECONDS + 60))
marker='QNX_PILOT_HELLO sysname=QNX release=8\.0([.][[:digit:]]+)? arch=x86_64 machine='

until LC_ALL=C grep -aqE "$marker" "$serial_log"; do
    if (( SECONDS >= deadline )) || ! kill -0 "$qemu_pid" 2>/dev/null; then
        echo "Guest hello marker missing. See $results_dir/logs." >&2
        exit 1
    fi
    sleep 0.1
done

observed_ns=$(python3 -c 'from time import monotonic_ns; print(monotonic_ns())')
grep -aE "$marker" "$serial_log" | tee -a "$results_dir/logs/versions.txt"
if [[ ${QNX_KEEP_SMOKE_IFS:-0} == 1 ]]; then
    cp -- hello.ifs "$results_dir/hello.ifs"
fi
printf '{\n  "hello_marker_observed": 1,\n  "boot_to_hello_ms": %d,\n  "ifs_bytes": %d\n}\n' \
    "$(((observed_ns - started_ns) / 1000000))" "$(stat -c %s hello.ifs)" \
    > "$results_dir/metrics.json.new"
mv -- "$results_dir/metrics.json.new" "$results_dir/metrics.json"
