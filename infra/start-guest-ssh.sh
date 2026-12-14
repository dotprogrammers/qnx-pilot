#!/bin/sh
# Runs only inside the disposable QNX guest.
set -e
trap 'echo QNX_PILOT_GUEST_INIT_FAILED >&2' EXIT
# This device is allocated in RAM by guest-ssh.build.
test -b /dev/pilotram0
mkqnx6fs -q /dev/pilotram0
mount -t qnx6 -o sync=none /dev/pilotram0 /tmp
chmod 1777 /tmp
io-sock -m pci -d vtnet_pci &
if ! if_up -p -r 30 vtnet0; then
    ifconfig -a >&2 || true
    slog2info >&2 || true
    exit 1
fi
ifconfig vtnet0 10.0.2.15/24 up
ifconfig vtnet0
devc-pty &
/usr/sbin/sshd -t -f /etc/ssh/sshd_config
exec /usr/sbin/sshd -D -e -f /etc/ssh/sshd_config
