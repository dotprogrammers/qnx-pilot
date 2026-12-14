#!/usr/bin/env bash
#
# record.sh — capture the QNX Pilot demo from the build host's Xvfb display.
#
# Runs ON the build host (qnx-build), in the same environment as the
# X display being recorded (host or toolchain container). The toolchain-infra
# worker provides Xvfb + noVNC; note the Software Center desktop (:99) is
# 1440x900 — record on a dedicated 1920x1080x24 Xvfb (e.g. :98). This script:
#   ffmpeg x11grab, 1920x1080 @ 30 fps, H.264 yuv420p, SILENT (no audio).
# Optional screen capture. The captioned cut uses video/render-demo.py.
#
# Usage (where the 1080p Xvfb lives):
#   export DISPLAY=:98                      # dedicated 1920x1080 recording display
#   export XAUTHORITY=/path/to/Xauthority   # if the display uses an auth file
#   bash record.sh                          # record until Ctrl-C
#   bash record.sh --duration 200           # safety cap in seconds
#   bash record.sh --display :98 --out-dir /root/qnx-pilot/recordings
#
# From the Mac:
#   scp video/record.sh qnx-build:/root/qnx-pilot/video/record.sh
#   ssh qnx-build 'DISPLAY=:98 bash /root/qnx-pilot/video/record.sh --duration 200'
#   (perform the demo shots in a second SSH session / noVNC on the same display)
#
# Stop: Ctrl-C (ffmpeg receives SIGINT directly and finalizes), or
#       `kill -TERM <script pid>` — the trap forwards a graceful SIGTERM to ffmpeg.
# Output: <out-dir>/qnx-pilot-demo-<UTC timestamp>.mp4  (never commit video binaries)
#
set -euo pipefail

WIDTH=1920
HEIGHT=1080
FPS=30
DISPLAY_NUM="${DISPLAY:-:99}"
OUT_DIR=""
DURATION=0

usage() {
  awk 'NR>1 && /^#/ {sub(/^# ?/, ""); print; next} NR>1 {exit}' "$0"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --display)  DISPLAY_NUM="${2:?--display needs a value, e.g. :99}"; shift 2 ;;
    --out-dir)  OUT_DIR="${2:?--out-dir needs a path}"; shift 2 ;;
    --duration) DURATION="${2:?--duration needs seconds}"; shift 2 ;;
    -h|--help)  usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

if ! [[ "$DURATION" =~ ^[0-9]+$ ]]; then
  echo "ERROR: --duration must be a non-negative integer (seconds)." >&2; exit 2
fi

# --- preflight -------------------------------------------------------------
command -v ffmpeg >/dev/null 2>&1 || {
  echo "ERROR: ffmpeg not found on this host. Install it first (toolchain-infra owns host setup)." >&2
  exit 1
}
if ! ffmpeg -hide_banner -demuxers 2>/dev/null | grep -q x11grab; then
  echo "ERROR: this ffmpeg build has no x11grab input (needs an X11-enabled build, e.g. rpmfusion ffmpeg on AlmaLinux)." >&2
  exit 1
fi
if ! ffmpeg -hide_banner -encoders 2>/dev/null | grep -q libx264; then
  echo "ERROR: this ffmpeg build has no libx264 encoder." >&2
  exit 1
fi

# Normalize ":99.0" -> ":99"; x11grab input is ":99.0+0,0".
DISP="${DISPLAY_NUM%%.*}"
[[ "$DISP" == :* ]] || DISP=":$DISP"
INPUT="${DISP}.0+0,0"

if command -v xdpyinfo >/dev/null 2>&1; then
  if ! xdpyinfo -display "$DISP" >/dev/null 2>&1; then
    echo "ERROR: cannot open X display $DISP. Is Xvfb running? (toolchain-infra sets it up)" >&2
    exit 1
  fi
  DIMS="$(xdpyinfo -display "$DISP" 2>/dev/null | awk '/dimensions:/{print $2; exit}')"
  if [[ -n "$DIMS" ]]; then
    XW="${DIMS%x*}"; XH="${DIMS#*x}"
    if (( XW < WIDTH || XH < HEIGHT )); then
      echo "ERROR: display $DISP is ${XW}x${XH}, smaller than ${WIDTH}x${HEIGHT}." >&2
      echo "       Restart Xvfb with: Xvfb $DISP -screen 0 ${WIDTH}x${HEIGHT}x24" >&2
      exit 1
    fi
  fi
else
  echo "WARN: xdpyinfo not available — skipping display preflight; ffmpeg will fail if $DISP is unreachable." >&2
fi

if [[ -z "$OUT_DIR" ]]; then
  if [[ -d /root/qnx-pilot ]]; then
    OUT_DIR=/root/qnx-pilot/recordings
  else
    OUT_DIR="$(cd "$(dirname "$0")" && pwd)/recordings"
  fi
fi
mkdir -p "$OUT_DIR"

FREE_KB="$(df -Pk "$OUT_DIR" | awk 'NR==2{print $4}')"
if [[ -n "$FREE_KB" ]] && (( FREE_KB < 1048576 )); then
  echo "ERROR: less than 1 GB free in $OUT_DIR — free disk space before recording." >&2
  exit 1
fi
OUT="$OUT_DIR/qnx-pilot-demo-$(date -u +%Y%m%dT%H%M%SZ).mp4"

echo "Recording X display $DISP at ${WIDTH}x${HEIGHT}@${FPS} (silent) -> $OUT"
if (( DURATION > 0 )); then
  echo "Safety cap: ${DURATION}s. Stop early with Ctrl-C."
else
  echo "No duration cap. Stop with Ctrl-C (file finalizes cleanly)."
fi
echo "Perform the demo shots on this display from another session. Rolling in 3s..."
sleep 3

# --- capture ---------------------------------------------------------------
FF_ARGS=(
  -hide_banner -loglevel warning -stats
  -f x11grab -draw_mouse 1 -video_size "${WIDTH}x${HEIGHT}" -framerate "$FPS"
  -i "$INPUT"
)
if (( DURATION > 0 )); then FF_ARGS+=(-t "$DURATION"); fi
FF_ARGS+=(
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -movflags +faststart
  "$OUT"
)

ffmpeg "${FF_ARGS[@]}" &
FFPID=$!
STOP_REQUESTED=0
# SIGTERM (not SIGINT) is forwarded: ffmpeg treats both as graceful finalize, and
# TERM is reliable across bash versions (bash 3.2 can discard INT during foreground sleeps).
trap 'STOP_REQUESTED=1; echo; echo "Stopping — finalizing $OUT ..."; kill -TERM "$FFPID" 2>/dev/null || true' INT TERM

# Poll instead of a bare `wait`: bash 3.2 defers traps during wait, which would
# deadlock Ctrl-C. The zombie guard avoids spinning on an exited-but-unreaped child.
while kill -0 "$FFPID" 2>/dev/null && [[ "$(ps -o state= -p "$FFPID" 2>/dev/null)" != Z* ]]; do
  sleep 0.5
done
RC=0
wait "$FFPID" || RC=$?
trap - INT TERM

# ffmpeg exits 0 on natural end; SIGINT-driven exits vary (0/130/255) but the
# MP4 is finalized. Judge success by the artifact, not the exit code alone.
if [[ -s "$OUT" ]]; then
  SIZE="$(du -h "$OUT" | awk '{print $1}')"
  echo "Saved: $OUT ($SIZE, ffmpeg exit $RC)"
  if command -v ffprobe >/dev/null 2>&1; then
    DUR="$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$OUT" 2>/dev/null || true)"
    if [[ -n "$DUR" ]]; then echo "Duration: ${DUR}s (contest limit for the final cut is under 180s)"; fi
  fi
  if (( STOP_REQUESTED == 0 && RC != 0 )); then
    echo "WARN: ffmpeg exited $RC without a stop request — inspect the log above." >&2
  fi
else
  echo "ERROR: no output produced (ffmpeg exit $RC). Check display $DISP and the log above." >&2
  exit 1
fi
