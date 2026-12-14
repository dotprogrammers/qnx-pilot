"""Capture the local E04 replay in a PTY and render the board-decision candidate."""
import errno
import json
import math
import os
from pathlib import Path
import pty
import subprocess
import sys
from time import monotonic

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "video/recordings"
REPLAY = "experiments/e04-live-mcp/replay.py"
FONTS = Path("/System/Library/Fonts")
TEXT, PALE = "#f4f6fb", "#c3d0df"
TEAL, GOLD = "#73e9cc", "#ffd287"
PANEL, EDGE = "#14243a", "#34506a"
FPS, CAPTURE_SECONDS = 30, 30


def capture_replay():
    # No interactive shell, input, inherited credentials, or desktop windows.
    master, slave = pty.openpty()
    start = monotonic()
    events = []
    command = [sys.executable, "-I", "-B", REPLAY]
    with subprocess.Popen(
        command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=slave,
        stderr=subprocess.DEVNULL, env={"LANG": "en_US.UTF-8", "PYTHONIOENCODING": "utf-8"},
    ) as process:
        os.close(slave)
        try:
            while True:
                try:
                    chunk = os.read(master, 65536)
                except OSError as error:
                    if error.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                events.append((monotonic() - start, chunk))
        finally:
            os.close(master)
        if process.wait() != 0:
            raise RuntimeError("E04 replay failed")

    transcript = b"".join(chunk for _, chunk in events).replace(b"\r\n", b"\n")
    expected = subprocess.check_output([*command, "--no-wait"], cwd=ROOT)
    if transcript != expected or b"RECORDED LIVE MCP SESSION  |  OFFLINE REPLAY" not in transcript:
        raise ValueError("Unexpected terminal output")
    if events[-1][0] >= CAPTURE_SECONDS - 2:
        raise ValueError("The capture leaves too little time to read the last lines")
    return events


class Shot:
    def __init__(self, tag, title, subtitle, caption, source):
        self.image = Image.new("RGB", (1920, 1080), "#091524")
        self.draw = ImageDraw.Draw(self.image)
        self.draw.rectangle((0, 0, 1920, 9), fill=TEAL)
        self.text(96, 52, "QNX PILOT", 24, TEAL, bold=True)
        self.text(320, 52, tag, 24, PALE, bold=True)
        self.text(96, 120, title, 69, TEXT, bold=True)
        self.text(100, 214, subtitle, 34, PALE)
        self.panel(96, 864, 1824, 993, "#172c45")
        self.draw.rounded_rectangle((96, 882, 103, 974), radius=3, fill=TEAL)
        for i, line in enumerate(caption):
            self.text(129, 886 + 44 * i, line, 35, TEXT)
        self.text(98, 1022, source, 22, PALE, mono=True)

    def text(self, x, y, value, size, color=TEXT, *, mono=False, bold=False):
        name = "Menlo.ttc" if mono else "Supplemental/Arial Bold.ttf" if bold else "Supplemental/Arial.ttf"
        font = ImageFont.truetype(FONTS / name, size)
        if x + self.draw.textlength(value, font=font) > 1818:
            raise ValueError(f"Text would be cropped: {value}")
        self.draw.text((x, y), value, font=font, fill=color, anchor="lt")

    def panel(self, x, y, right, bottom, fill=PANEL):
        self.draw.rounded_rectangle((x, y, right, bottom), radius=18, fill=fill, outline=EDGE, width=2)

    def rows(self, rows):
        for i, (label, title, detail) in enumerate(rows):
            y = 316 + i * 171
            self.panel(96, y, 1824, y + 153)
            self.text(133, y + 31, label, 24, TEAL, bold=True)
            self.text(391, y + 26, title, 43, TEXT, bold=True)
            self.text(391, y + 85, detail, 30, PALE)


def terminal_shot(output):
    shot = Shot("E04 / HOST TERMINAL CAPTURE", "Watch the host workflow.",
                "Local playback of a separate recorded MCP client session.",
                ("The stdio client compiled, booted, deployed and ran the QNX probe.",
                 "This terminal is replaying verified calls. Replay waits are compressed."),
                "E04  /  experiments/e04-live-mcp/replay.py  /  CAPTURED IN AN ISOLATED PTY")
    shot.panel(96, 279, 1824, 839, "#0c1829")
    shot.text(132, 304, "$ python3 -I -B experiments/e04-live-mcp/replay.py", 27, TEXT, mono=True)
    lines = output.decode("utf-8", errors="ignore").splitlines()
    if not lines:
        return shot
    shot.text(132, 351, lines[0], 29, TEAL, mono=True)
    shot.draw.line((132, 392, 1787, 392), fill=EDGE, width=2)
    for i, line in enumerate(lines[1:][-11:]):
        color = TEAL if line.startswith("[RECORDED]") else PALE
        shot.text(132, 413 + i * 36, line, 28, color, mono=True)
    return shot


def opening():
    shot = Shot("INDUSTRIAL CONTROLS / BOARD TEST", "One board slot. What should we test?",
                "A controls team has a change to a timer-driven sensor service.",
                ("First, confirm the program deploys and runs in QNX.",
                 "Use the board slot to check the schedule under the expected load."),
                "QNX PILOT  /  RECORDED HOST WORKFLOW + QEMU MEASUREMENTS")
    shot.rows([
        ("ON THE HOST", "Build, boot and deploy", "Run the program on a QNX 8.0 guest."),
        ("IN QEMU", "Measure the interval error", "Use a requested period of 1 millisecond."),
        ("ON THE BOARD", "Validate the schedule", "Measure delay and missed ticks on the physical target."),
    ])
    return shot


def cli_shot():
    shot = Shot("E02 / SEPARATE CLI RUN", "Deployment worked in the guest.",
                "In E02, Pilot built and booted a fresh QNX 8.0 image under QEMU TCG.",
                ("The serial transfer passed its checksum check. The deployed probe exited 0.",
                 "E02 ran a separate latency call next. Its results drive the board-test decision."),
                "E02  /  experiments/e02-pilot-serial/  /  RECORDED CLI RECEIPT SUMMARY")
    shot.rows([
        ("DEPLOY", "Serial transfer verified", "No network interface in the QNX guest."),
        ("RUN", "Exit status 0", "The transferred executable ran in the QNX 8.0.0 guest."),
        ("MEASURE", "100 wake-up intervals", "Independent latency call at a requested period of 1 ms."),
    ])
    return shot


def histogram():
    data = json.loads((ROOT / "experiments/e02-pilot-serial/latency.json").read_bytes())
    bins = data["histogram"]
    assert data["samples"] == 100 and data["period_us"] == 1000
    assert [bucket["upper_us"] for bucket in bins[-3:]] == [250, 500, None]
    counts = [sum(bucket["count"] for bucket in bins[:-2]), bins[-2]["count"], bins[-1]["count"]]
    assert sum(counts) == data["samples"] and counts[-1] == 99
    shot = Shot("E02 / QEMU TCG MEASUREMENT", "99 of 100 intervals were off by ≥500 µs.",
                "Requested period 1 ms  •  Absolute deviation of each wake-up interval from that period",
                ("With this much interval error in QEMU, board timing is still unverified.",
                 "The next test should measure the actual schedule on the target board."),
                "E02  /  latency.json  /  HISTOGRAM FROM THE SEPARATE CLI LATENCY CALL")
    shot.panel(96, 314, 1824, 801)
    shot.text(141, 354, "ABSOLUTE INTERVAL ERROR", 24, PALE, bold=True)
    for i, (name, count) in enumerate(zip(("Below 250 µs", "250 to <500 µs", "500 µs and above"), counts)):
        y = 436 + 105 * i
        shot.text(141, y + 5, name, 34)
        shot.draw.rounded_rectangle((535, y, 1650, y + 48), radius=8, fill="#21364e")
        if count:
            shot.draw.rounded_rectangle((535, y, 535 + round(1115 * count / data["samples"]), y + 48),
                                        radius=5, fill=GOLD if i == 2 else TEAL)
        shot.text(1688, y + 5, str(count), 37, GOLD if i == 2 else TEAL, bold=True)
    return shot


def board_shot():
    shot = Shot("NEXT TEST / PHYSICAL QNX TARGET", "Confirm the 1 ms schedule on the board.",
                "Repeat the timing test on the board using the service's intended configuration.",
                ("Use the intended priority, CPU affinity and representative I/O load.",
                 "Record interval error and missed ticks, including under peak expected load."),
                "PROPOSED TARGET-BOARD TEST  /  MEASUREMENTS PENDING")
    shot.rows([
        ("CONFIGURE", "Use the intended QNX scheduling settings", "Match service priority and CPU affinity."),
        ("EXERCISE", "Run with representative I/O and CPU load", "Include the busiest expected operating condition."),
        ("RECORD", "Capture interval error and missed ticks", "Compare against the control loop's timing budget."),
    ])
    return shot


def closing():
    shot = Shot("DECISION / ACCEPTANCE", "Keep the deployment result. Verify the timing.",
                "Use the control loop's own deadline and jitter budget as the acceptance criteria.",
                ("Confirm the schedule on the target board before making a hardware timing claim.",
                 "If the board misses the budget, investigate scheduling and load, then measure again."),
                "QNX PILOT  /  E02 CLI EVIDENCE + E04 RECORDED MCP HOST REPLAY")
    shot.rows([
        ("VERIFIED", "The probe deployed and ran on QNX", "E02 serial checksum and exit status."),
        ("OBSERVED", "Large interval error under QEMU", "99 of 100 observations were off by at least 500 µs."),
        ("NEXT", "Measure board timing before sign-off", "Check the control loop's deadline and jitter budget."),
    ])
    return shot


def render(events):
    frames = OUTPUT / "board-decision-frames"
    frames.mkdir(exist_ok=True)
    timing = []
    total_frames = 0

    def add(shot, frame_count):
        nonlocal total_frames
        name = f"frame-{len(timing):03d}.png"
        shot.image.save(frames / name)
        timing.append((name, frame_count))
        total_frames += frame_count

    add(opening(), 12 * FPS)
    # Use the actual captured arrival times, quantized to the video frame grid.
    # Coalesce chunks arriving in the same frame and keep the recorded banner pinned.
    updates = {0: b""}
    for stamp, chunk in events:
        index = math.ceil(stamp * FPS)
        updates[index] = updates.get(index, b"") + chunk
    output = b""
    positions = [*sorted(updates), CAPTURE_SECONDS * FPS]
    for start, end in zip(positions, positions[1:]):
        output += updates[start]
        add(terminal_shot(output), end - start)
    add(cli_shot(), 14 * FPS)
    add(histogram(), 21 * FPS)
    add(board_shot(), 17 * FPS)
    add(closing(), 16 * FPS)

    manifest = ["ffconcat version 1.0"]
    for name, frame_count in timing:
        # PNG demuxing defaults to a 25 Hz base. Set 30 Hz for frame-accurate updates.
        manifest.extend((f"file '{name}'", "option framerate 30", f"duration {frame_count / FPS:.9f}"))
    manifest.extend((f"file '{timing[-1][0]}'", "option framerate 30"))
    timeline = frames / "timeline.ffconcat"
    timeline.write_text("\n".join(manifest) + "\n")
    temporary = OUTPUT / "qnx-pilot-board-decision-rendering.mp4"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y", "-f", "concat", "-safe", "0",
        "-i", str(timeline), "-vf", "fps=30", "-frames:v", str(total_frames), "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(temporary),
    ], check=True)
    temporary.replace(OUTPUT / "qnx-pilot-board-decision.mp4")


if __name__ == "__main__":
    OUTPUT.mkdir(exist_ok=True)
    capture = capture_replay()
    (OUTPUT / "board-decision-pty.json").write_text(json.dumps(
        [{"elapsed_seconds": t, "stdout_hex": data.hex()} for t, data in capture], indent=2
    ) + "\n")
    render(capture)
