"""Render the recommended board-test cut from the existing public recordings."""
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
E06 = ROOT / "experiments/e06-live-cli"
BASE = runpy.run_path(str(HERE / "render-board-decision.py"))
Shot = BASE["Shot"]
TEXT, PALE, TEAL, GOLD, EDGE = (BASE[key] for key in ("TEXT", "PALE", "TEAL", "GOLD", "EDGE"))
FPS = 30
CLI_SECONDS = 36


def load_cast():
    evidence = json.loads((E06 / "evidence.json").read_bytes())
    cast = (E06 / "live.cast").read_bytes()
    transcript = (E06 / "transcript.txt").read_bytes()
    if (sha256(cast).hexdigest() != evidence["terminal_sha256"] or
            sha256(transcript).hexdigest() != evidence["transcript_sha256"]):
        raise ValueError("E06 cast or transcript hash changed")
    header, *events = map(json.loads, cast.splitlines())
    times = [time for time, _, _ in events]
    if (header["version"] != 2 or len(events) != 4 or
            not all(kind == "o" for _, kind, _ in events) or
            times != sorted(times) or times[0] < 0 or times[-1] >= CLI_SECONDS or
            times[0] != evidence["first_output_offset_seconds"] or
            times[-1] != evidence["last_output_offset_seconds"]):
        raise ValueError("Unexpected E06 cast events or timing")
    original = "".join(payload for _, _, payload in events)
    if original.replace("\r\n", "\n").encode() != transcript:
        raise ValueError("E06 cast text differs from the transcript")
    return evidence, events


def host_workflow(evidence):
    shot = Shot("E06 / PREPARATION BEFORE THE TAKE", "What Pilot does on the host.",
                "The CLI drives the licensed QNX tools on an SSH build host.",
                ("Pilot builds the program, boots a fresh guest and transfers the executable.",
                 "The next shot begins with that transferred copy ready to run."),
                "E06  /  evidence.json  /  SETUP VERIFIED AGAINST THE RECORDED RECEIPTS")
    deploy = evidence["setup_and_teardown"]["deploy"]["elapsed_seconds"]
    shot.rows([
        ("BUILD", "Cross-compile with qcc and assemble with mkifs", "Produce the executable and a bootable QNX 8.0 Multiboot image."),
        ("BOOT", "Start QNX on x86_64 QEMU", "Use TCG and wait for a serial-ready guest with networking off."),
        ("DEPLOY", "Transfer and check the executable", f'Serial checksum gate passed for {evidence["artifact_bytes"]:,} bytes in {deploy:.3f} s.'),
    ])
    return shot


def terminal_shot(output, phase):
    captions = {
        "launch": ("Pilot runs the executable that was already transferred into the guest.",
                   "This recording keeps the original time between command and response."),
        "serial": ("The CLI connects to the build host over SSH. The guest has no network.",
                   "Pilot sends the request to the guest's managed serial console."),
        "measure": ("The probe measures 100 wake-up intervals against a requested 1 ms period.",
                    "The response time includes host and serial transport."),
        "response": ("The filtered response identifies QNX 8.0.0, the serial channel and exit zero.",
                     "The values above describe this E06 run under QEMU emulation."),
    }
    shot = Shot("E06 / RECORDED LIVE CLI EXECUTION", "Run the deployed program.",
                "Recorded terminal output with allowlisted guest fields and the original wait.",
                captions[phase], "E06  /  experiments/e06-live-cli/live.cast  /  ORIGINAL EVENT TIMING")
    shot.panel(96, 278, 1824, 838, "#0c1829")
    y = 315
    for line in output.splitlines():
        if line.startswith("$ "):
            # Split after the existing separator. Continuation adds no prompt,
            # indentation, visible escape, or other characters to the command.
            edge = line.index(" --name ") + 1
            pieces = (line[:edge], line[edge:])
            assert "".join(pieces) == line
        else:
            pieces = (line,)
        tone = TEAL if line.startswith(("LIVE ", "Guest:")) else TEXT
        for piece in pieces:
            shot.text(133, y, piece, 34, tone, mono=True)
            y += 48
    if phase != "response":
        shot.draw.line((132, 680, 1787, 680), fill=EDGE, width=2)
        shot.text(133, 717, "WAITING FOR THE RECORDED RESPONSE", 25, GOLD, bold=True)
    return shot


def timed_cli(events):
    arrivals = {}
    for elapsed, _, payload in events:
        frame = ceil(elapsed * FPS)
        arrivals[frame] = arrivals.get(frame, "") + payload
    first_response = ceil(events[2][0] * FPS)
    phases = {0: "launch", 6 * FPS: "serial", 12 * FPS: "measure", first_response: "response"}
    cuts = sorted({*arrivals, *phases, CLI_SECONDS * FPS})
    output = ""
    for start, end in zip(cuts, cuts[1:]):
        output += arrivals.get(start, "")
        if start in phases:
            phase = phases[start]
        yield terminal_shot(output, phase), end - start


def mcp_shot():
    # Select complete lines printed by the offline replay itself.
    replay = subprocess.check_output(
        [sys.executable, "-I", "-B", BASE["REPLAY"], "--no-wait"], cwd=ROOT, text=True,
    ).splitlines()
    run_start = next(i for i, line in enumerate(replay) if line.startswith("[RECORDED] qnx_run"))
    latency_start = next(i for i, line in enumerate(replay) if line.startswith("[RECORDED] qnx_latency"))
    excerpt = [replay[0], *replay[run_start:latency_start - 1]]
    shot = Shot("E04 / OFFLINE MCP REPLAY", "The MCP client uses the same tools.",
                "This excerpt comes from a separate recorded MCP stdio session.",
                ("The E04 replay shows the MCP client invoking the matching qnx_run tool.",
                 "Both entry points report the guest result through Pilot."),
                "E04  /  experiments/e04-live-mcp/replay.py  /  OFFLINE REPLAY EXCERPT")
    shot.panel(96, 278, 1824, 838, "#0c1829")
    for index, line in enumerate(excerpt):
        shot.text(133, 315 + 51 * index, line, 30, TEAL if index < 2 else PALE, mono=True)
    return shot


def closing():
    shot = Shot("DECISION / ACCEPTANCE", "Verify the timing on the board.",
                "Compare the physical target's results with the control loop's timing budget.",
                ("The QNX guest run confirms deployment and execution.",
                 "Use the board slot to confirm scheduling under the load the service will face."),
                "QNX PILOT  /  E06 RECORDED EXECUTION  /  E02 EMULATED TIMING  /  PROPOSED BOARD TEST")
    shot.rows([
        ("VERIFIED", "Deployed probe ran on QNX 8.0.0", "E06 reports serial execution and exit status zero."),
        ("OBSERVED", "The emulated intervals varied widely", "E02 recorded 99 of 100 intervals off by at least 500 µs."),
        ("NEXT", "Validate the schedule before sign-off", "Use the intended priority, CPU affinity and expected I/O load."),
    ])
    return shot


def render():
    evidence, events = load_cast()
    output = HERE / "recordings"
    frames = output / "board-decision-live-frames"
    frames.mkdir(parents=True, exist_ok=True)
    shots = [
        (BASE["opening"](), 12 * FPS),
        (host_workflow(evidence), 14 * FPS),
        *timed_cli(events),
        (mcp_shot(), 12 * FPS),
        (BASE["histogram"](), 21 * FPS),
        (BASE["board_shot"](), 17 * FPS),
        (closing(), 16 * FPS),
    ]
    manifest = ["ffconcat version 1.0"]
    for index, (shot, frame_count) in enumerate(shots):
        name = f"shot-{index:02d}.png"
        shot.image.save(frames / name)
        manifest.extend((f"file '{name}'", f"option framerate {FPS}", f"duration {frame_count / FPS:.9f}"))
    manifest.extend((f"file '{name}'", f"option framerate {FPS}"))
    timeline = frames / "timeline.ffconcat"
    timeline.write_text("\n".join(manifest) + "\n")
    total = sum(frame_count for _, frame_count in shots)
    if not 0 < total < 180 * FPS:
        raise ValueError("Demo must be under 180 seconds")
    pending = output / "qnx-pilot-board-decision-live-rendering.mp4"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
        "-f", "concat", "-safe", "0", "-i", str(timeline),
        "-vf", f"fps={FPS}", "-frames:v", str(total), "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(pending),
    ], check=True)
    pending.replace(output / "qnx-pilot-board-decision-live.mp4")


if __name__ == "__main__":
    render()
