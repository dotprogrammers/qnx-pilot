#!/usr/bin/env bash
# Run as the qnx user inside qnx-pilot-toolchain after deploying and activating the license.
set -euo pipefail

if [[ $# != 1 || ! -f "$1" || ! -r "$1" ]]; then
    echo "Usage: $0 /path/to/private-qsc-options-file" >&2
    exit 2
fi

options=$(realpath -- "$1")
qsc="$HOME/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt"
destination=/opt/qnx/qnx800
baseline=com.qnx.qnx800
image=com.qnx.qnx800.quickstart.qemu

if [[ ! -x "$qsc" ]]; then
    printf 'QNX Software Center CLI is unavailable at %s\n' "$qsc" >&2
    exit 2
fi

umask 077
exec 9>"$HOME/.install-sdp.lock"
flock -n 9 || { echo 'Another SDP install is running.' >&2; exit 1; }

# Always pass the options file to QSC itself. The wrapper never loads its contents.
"$qsc" "@$options" -mirrorBaseline qnx800

if [[ ! -f "$destination/qnxsdp-env.sh" ]]; then
    "$qsc" "@$options" -listQuery "Q:select(iu | iu.id == '$baseline')"
    "$qsc" "@$options" -destination "$destination" -installBaseline "$baseline"
fi

if [[ ! -f "$destination/qnxsdp-env.sh" ]]; then
    echo 'Software Center returned without creating the SDP environment.' >&2
    exit 1
fi

if [[ ! -f "$destination/images/qemu/unpack_qemu_image.sh" ]]; then
    "$qsc" "@$options" -destination "$destination" \
        -listQuery "Q:select(iu | iu.id == '$image')"
    "$qsc" "@$options" -destination "$destination" -installPackage "$image"
fi

test -s "$destination/images/qemu/unpack_qemu_image.sh" || {
    echo 'The QEMU Quick Start Target Image unpacker is missing.' >&2
    exit 1
}
printf 'SDP and QEMU target image are installed in %s\n' "$destination"
