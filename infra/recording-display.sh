#!/usr/bin/env bash
set -euo pipefail

if [[ ${1:-} == session ]]; then
    export XDG_RUNTIME_DIR=/recordings/.display
    mkdir -p -m 0700 "$XDG_RUNTIME_DIR"
    xauth -f "$XAUTHORITY" add "$DISPLAY" MIT-MAGIC-COOKIE-1 "$(mcookie)" 2>/dev/null
    Xvfb "$DISPLAY" -screen 0 1920x1080x24 -nolisten tcp -auth "$XAUTHORITY" &
    for attempt in {1..30}; do
        if xdpyinfo >/dev/null 2>&1; then break; fi
        sleep 0.2
    done
    xdpyinfo >/dev/null
    openbox --sm-disable &
    xterm -title "QNX Pilot demo" &
    x11vnc -storepasswd "$(cat /recordings/novnc-access.txt)" "$XDG_RUNTIME_DIR/vnc.passwd" >/dev/null
    x11vnc -display :98 -auth "$XAUTHORITY" -localhost -rfbport 5901 \
        -rfbauth "$XDG_RUNTIME_DIR/vnc.passwd" -forever -nevershared -dontdisconnect -nosel -quiet &
    exec websockify --web /usr/share/novnc 0.0.0.0:6081 127.0.0.1:5901
fi

infra_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
workspace=$(dirname -- "$infra_dir")
recordings="$workspace/recordings"
container=qnx-pilot-recording
image="$container:ubuntu24.04"
exec 9>"$infra_dir/recording-display.lock"
flock 9

install -d -m 0755 -o 10001 -g 10001 "$recordings"
if [[ ! -f "$recordings/novnc-access.txt" ]]; then
    (
        umask 077
        temporary=$(mktemp "$recordings/.novnc-access.XXXXXX")
        trap 'rm -f -- "$temporary"' EXIT
        head -c 6 /dev/urandom | base64 > "$temporary"
        chown 10001:10001 "$temporary"
        mv -- "$temporary" "$recordings/novnc-access.txt"
    )
fi

if ! docker image inspect "$image" >/dev/null 2>&1; then
    docker build --tag "$image" - < "$infra_dir/recording.Dockerfile"
fi
if docker container inspect "$container" >/dev/null 2>&1; then
    if [[ $(docker inspect -f '{{index .Config.Labels "org.qnx-pilot.recording"}}' "$container") != 1 ]]; then
        echo "Unexpected owner for container $container." >&2
        exit 1
    fi
    if [[ $(docker inspect -f '{{.State.Running}}' "$container") != true ]]; then
        docker start "$container" >/dev/null
    fi
else
    docker run -d --init --name "$container" --label org.qnx-pilot.recording=1 \
        --security-opt no-new-privileges --cap-drop ALL --shm-size 128m \
        --publish 127.0.0.1:6081:6081 \
        --mount "type=bind,src=$workspace,dst=/work,readonly" \
        --mount "type=bind,src=$recordings,dst=/recordings" \
        --env DISPLAY=:98 --env XAUTHORITY=/recordings/.display/Xauthority \
        "$image" bash /work/infra/recording-display.sh session >/dev/null
fi
for attempt in {1..30}; do
    if curl --noproxy '*' -fsS --max-time 1 http://127.0.0.1:6081/vnc.html >/dev/null 2>&1; then
        printf 'Recording noVNC: http://127.0.0.1:6081/vnc.html (forward over SSH)\n'
        exit 0
    fi
    sleep 1
done
exit 1
