#!/usr/bin/env bash
set -euo pipefail

installer_name=qnx-setup-2.0.4-202501021438-linux.run
installer="/opt/qnx/downloads/$installer_name"
access_file=/work/infra/novnc-access.txt
runtime=$(mktemp -d)
pids=()

cleanup() {
    if (( ${#pids[@]} )); then
        kill "${pids[@]}" 2>/dev/null || true
        wait "${pids[@]}" 2>/dev/null || true
    fi
    rm -rf -- "$runtime"
}
trap cleanup EXIT
trap 'exit 0' TERM INT

export DISPLAY=:99
export XAUTHORITY="$runtime/Xauthority"
export XDG_RUNTIME_DIR="$runtime"
export GDK_BACKEND=x11
xauth -f "$XAUTHORITY" add "$DISPLAY" MIT-MAGIC-COOKIE-1 "$(mcookie)" >/dev/null 2>&1

Xvfb "$DISPLAY" -screen 0 1440x900x24 -nolisten tcp -auth "$XAUTHORITY" &
pids+=("$!")
for attempt in {1..50}; do
    if xdpyinfo >/dev/null 2>&1; then
        break
    fi
    sleep 0.2
done
xdpyinfo >/dev/null

openbox --sm-disable &
pids+=("$!")
x11vnc -storepasswd "$(cat "$access_file")" "$runtime/vnc.passwd" >/dev/null
x11vnc -display "$DISPLAY" -auth "$XAUTHORITY" -localhost -rfbport 5900 \
    -rfbauth "$runtime/vnc.passwd" -forever -nevershared -dontdisconnect -nosel -quiet &
pids+=("$!")
websockify --web /usr/share/novnc 0.0.0.0:6080 127.0.0.1:5900 &
pids+=("$!")

cd "$HOME"
(
    qsc=/opt/qnx/qnxsoftwarecenter/qnxsoftwarecenter
    qsc_default="$HOME/qnx/qnxsoftwarecenter/qnxsoftwarecenter"
    while [[ ! -x "$qsc" && ! -x "$qsc_default" && ! -x "$installer" ]]; do
        xmessage -center -timeout 15 -title "QNX Software Center setup" \
            "Waiting for the owner to upload $installer_name to /opt/qnx/downloads." || true
    done

    if [[ ! -x "$qsc" && ! -x "$qsc_default" ]]; then
        if [[ $(stat -c %s "$installer") != 104701288 ]] ||
            ! printf '%s  %s\n' bca161a97ab3e14189cf8e7c8227fb7d "$installer" | md5sum --status -c -; then
            xmessage -center -title "QNX Software Center setup" \
                "Installer failed the size or checksum check. Replace it with the official QNX Linux installer, then restart the container."
            exit 1
        fi
        # The Linux installer reads license acceptance from a terminal.
        xterm -T "QNX Software Center installer" -geometry 113x38 \
            -e "$installer" disable-auto-start "$HOME/qnx"
    fi

    if [[ ! -x "$qsc" ]]; then
        qsc="$qsc_default"
    fi
    if [[ ! -x "$qsc" ]]; then
        xmessage -center -title "QNX Software Center setup" \
            "Install QNX Software Center in its default location or /opt/qnx, then restart the container."
        exit 1
    fi
    while true; do
        # The GUI installer can auto-start QSC. Reuse that instance when present.
        if pgrep -f "^$qsc([[:space:]]|$)" >/dev/null; then
            sleep 5
            continue
        fi
        dbus-run-session -- "$qsc" >/dev/null 2>&1 || true
        xmessage -center -title "QNX Software Center setup" \
            "QNX Software Center closed. Select Open to launch it again." -buttons Open:0 || true
    done
) &
pids+=("$!")

# End the container if any infrastructure process dies. The browser can stay
# up long enough to show installer errors even if setup exits.
wait -n "${pids[@]:0:4}"
