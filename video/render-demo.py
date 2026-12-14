"""Render the captioned demo from published experiment extracts. No VM or network access."""
from datetime import datetime
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "video/recordings"
E01 = ROOT / "experiments/e01-hello-qemu"
E02 = ROOT / "experiments/e02-pilot-serial"
E03 = ROOT / "experiments/e03-sensor-actor"
E04 = ROOT / "experiments/e04-live-mcp"
W, H = 1920, 1080
INK, MUTED = "#f1f7ff", "#b3c7db"
TEAL, BLUE, AMBER = "#78efd5", "#a9cafe", "#ffcf8b"
PANEL, BORDER = "#111f33", "#30445c"


def read_json(path):
    return json.loads(path.read_text())


def excerpt(path, prefix):
    return next(line for line in path.read_text().splitlines() if line.startswith(prefix))


def font(size, face):
    choice = {
        "regular": "Supplemental/Arial.ttf",
        "bold": "Supplemental/Arial Bold.ttf",
        "mono": "Menlo.ttc",
    }
    return ImageFont.truetype(Path("/System/Library/Fonts") / choice[face], size)


class Frame:
    def __init__(self, index, label, title, subtitle, caption, source):
        self.image = Image.new("RGB", (W, H), "#091322")
        self.d = ImageDraw.Draw(self.image)
        self.d.rectangle((0, 0, W, 9), fill=TEAL)
        self.label(96, 48, "QNX PILOT", TEAL)
        self.label(314, 48, label, MUTED)
        self.label(1728, 48, f"{index:02d} / 10", MUTED)
        self.text(96, 116, title, 76, INK, "bold")
        self.text(100, 218, subtitle, 34, MUTED)
        self.box(96, 864, 1824, 994, "#142740")
        self.d.rounded_rectangle((96, 882, 103, 976), radius=3, fill=TEAL)
        for i, line in enumerate(caption):
            self.text(130, 885 + 45 * i, line, 35, INK)
        self.text(98, 1021, source, 22, MUTED, "mono")

    def text(self, x, y, value, size, color=INK, face="regular", limit=1825):
        f = font(size, face)
        if x + self.d.textlength(value, font=f) > limit:
            raise ValueError(f"Text exceeds its panel: {value}")
        self.d.text((x, y), value, font=f, fill=color, anchor="lt")

    def label(self, x, y, value, color=BLUE):
        self.text(x, y, value, 23, color, "bold")

    def box(self, x, y, right, bottom, fill=PANEL):
        self.d.rounded_rectangle((x, y, right, bottom), radius=20, fill=fill, outline=BORDER, width=2)

    def terminal(self, label, lines, y=302):
        height = 74 + len(lines) * 46 + 19
        if y + height > 846:
            raise ValueError("Terminal panel overlaps caption")
        self.box(96, y, 1824, y + height)
        self.label(130, y + 24, label)
        self.d.line((130, y + 61, 1790, y + 61), fill=BORDER, width=2)
        for index, (line, color) in enumerate(lines):
            self.text(130, y + 82 + index * 46, line, 31, color, "mono")
        return y + height

    def card(self, x, y, right, label, value, note, color=TEAL):
        self.box(x, y, right, y + 170)
        self.label(x + 26, y + 23, label)
        self.text(x + 26, y + 57, value, 56, color, "bold", right - 15)
        self.text(x + 26, y + 128, note, 25, MUTED, limit=right - 15)


def elapsed(step):
    start = datetime.fromisoformat(step["started_at"])
    finish = datetime.fromisoformat(step["finished_at"])
    return f"{(finish - start).total_seconds():.0f} s"


def field_lines(document, keys):
    return [(f"  {json.dumps(key)}: {json.dumps(document[key], ensure_ascii=False)}", TEAL) for key in keys]


def scenes():
    steps = {step["tool"]: step for step in read_json(E02 / "steps.json")}
    latency = read_json(E02 / "latency.json")
    run = json.loads(excerpt(E02 / "run.txt", "QNX_PILOT_LATENCY ").split(" ", 1)[1])
    actor_serial = E03 / "serial.txt"
    actor = json.loads(excerpt(actor_serial, '{"device":'))
    hello = read_json(E01 / "metrics.json")

    frame = Frame(1, "THE PROBLEM", "The build is only half the job.",
                  "QNX Pilot connects a developer or an AI agent to a real QNX 8.0 target.",
                  ("An agent can write the program. It still needs to build, boot and check it.",
                   "Pilot gives each step a typed tool and a receipt you can inspect."),
                  "RECORDED CLI + MCP  /  14 DEC 2026  /  ENGLISH CAPTIONS")
    for x, title, value, note in [(96, "01 / BUILD", "Compile", "QNX SDP 8.0"),
                                   (678, "02 / BOOT", "Start QNX", "x86_64 guest under emulation"),
                                   (1260, "03 / VERIFY", "Read evidence", "Guest output and timing")]:
        frame.card(x, 435, x + 564, title, value, note)
    yield 10, frame

    frame = Frame(2, "E01 / TOOLCHAIN SMOKE TEST", "First, prove the target.",
                  "An independent smoke test boots its own hello image.",
                  ("The guest identifies itself as QNX 8.0.0 on x86_64.",
                   "The 2,322 ms boot-to-hello measurement belongs to this smoke test."),
                  "E01  /  logs/serial.txt  +  metrics.json  /  infra/smoke-hello.sh")
    marker = excerpt(E01 / "logs/serial.txt", "QNX_PILOT_HELLO").split(" machine=", 1)[0]
    frame.terminal("RECORDED GUEST SERIAL  /  EXCERPT", [(marker, TEAL)], y=329)
    frame.card(96, 534, 720, "BOOT TO HELLO", f'{hello["boot_to_hello_ms"]:,} ms',
               "Independent hello IFS")
    frame.card(740, 534, 1364, "TARGET", "x86_64", "QNX release 8.0.0")
    yield 13, frame

    frame = Frame(3, "E02 / BUILD & PACKAGE", "From source to a bootable image.",
                  "Pilot CLI drives the licensed Linux build host over SSH.",
                  ("qcc selects the QNX x86_64 toolchain. mkifs packs the probe and boot files.",
                   "Pilot records each call. The host address and account are omitted."),
                  "E02  /  steps.json  /  qnx_pilot/ssh.py")
    build = steps["build"]["arguments"]
    mkifs = steps["mkifs"]["arguments"]
    frame.terminal("RECORDED CLI COMMANDS  /  WAITS EDITED", [
        ("$ pilot build \\", INK),
        (f'    --source {build["sources"][0]} \\', INK),
        (f'    --output {build["output"]}', INK),
        (f'SDP 8.0  ·  qcc -Vgcc_ntox86_64  ·  {elapsed(steps["build"])} elapsed', TEAL),
        ("$ pilot mkifs \\", INK),
        (f'    --buildfile {mkifs["buildfile"]} \\', INK),
        (f'    --output {mkifs["output"]}', INK),
        (f'QNX mkifs -v  ·  {elapsed(steps["mkifs"])} elapsed', TEAL),
    ])
    frame.text(100, 791, "pilot = python3.11 -m qnx_pilot --backend ssh", 24, MUTED, "mono")
    yield 17, frame

    frame = Frame(4, "E02 / BOOT", "The guest announces readiness.",
                  "Pilot boots the standalone Multiboot IFS in headless QEMU with TCG.",
                  ("The image runs its embedded probe during startup.",
                   "The console-ready marker is the signal Pilot uses before deployment."),
                  "E02  /  steps.json  +  serial.txt")
    boot = steps["boot"]["arguments"]
    serial = E02 / "serial.txt"
    frame.terminal(f'RECORDED CLI + GUEST SERIAL EXCERPT  /  {elapsed(steps["boot"])} WAIT EDITED', [
        (f'$ pilot boot --ifs {boot["ifs"]} \\', INK),
        (f'    --serial-marker {boot["serial_marker"]} --wait {boot["wait"]}', INK),
        ("", INK),
        (excerpt(serial, "Loading IFS"), MUTED),
        (excerpt(serial, "QNX Pilot 8.0"), TEAL),
        ("[startup probe output omitted]", MUTED),
        (excerpt(serial, "QNX_PILOT_CONSOLE_READY"), TEAL),
    ])
    yield 18, frame

    frame = Frame(5, "E02 / DEPLOY", "Transfer an executable over serial.",
                  "The QNX guest has no network interface in this run.",
                  ("Pilot checks the guest release, sends the binary and verifies its checksum.",
                   "The actual transfer took 125 seconds. The wait is edited here."),
                  "E02  /  steps.json (deploy receipt digest)  /  qnx_pilot/serial_console.py")
    artifact = steps["deploy"]["arguments"]["artifact"]
    frame.terminal("RECORDED CLI COMMAND  /  VERIFIED RESULT SUMMARY", [
        (f"$ pilot deploy --artifact {artifact}", INK),
        ("", INK),
        (f'Guest release         {steps["deploy"]["guest"][0]}', TEAL),
        ("Guest channel         serial", TEAL),
        ("File checksum         verified", TEAL),
        ("Deployed executable   /tmp/qnx-pilot/clockcycles-probe", TEAL),
    ])
    frame.text(100, 735, f'{elapsed(steps["deploy"])} in the original run', 43, AMBER, "bold")
    yield 18, frame

    frame = Frame(6, "E02 / RUN", "Execute the transferred copy.",
                  "The program runs from the serial deployment directory in the guest.",
                  ("Exit status zero confirms the transferred executable ran.",
                   "The next screen shows the results of a separate latency call."),
                  "E02  /  run.txt  +  steps.json (run receipt digest)")
    run_args = steps["run"]["arguments"]
    frame.terminal(f'RECORDED CLI + GUEST JSON EXCERPT  /  {elapsed(steps["run"])} WAIT EDITED', [
        (f'$ pilot run --name {run_args["name"]} \\', INK),
        (f'    --arg {run_args["args"][0]} --arg {run_args["args"][1]} --timeout {run_args["timeout"]}', INK),
        ("", INK),
        ("QNX_PILOT_LATENCY  [selected fields]", BLUE),
        *field_lines(run, ("samples", "period_us", "p50_us", "p99_us")),
        ("Program exit status   0  (Pilot receipt)", TEAL),
    ])
    yield 15, frame

    frame = Frame(7, "E02 / MEASURE & STOP", "Measure the timing error.",
                  "A separate 100-sample call measures absolute wake-up interval error.",
                  ("99 of 100 samples were at least 500 µs off the requested interval.",
                   "TCG and host scheduling affect timing. The CLI then stopped the VM."),
                  "E02  /  latency.json  +  steps.json  /  stop receipt 5d185e700ea0…")
    args = steps["latency"]["arguments"]
    frame.terminal("RECORDED CLI  /  LATENCY AND STOP WAITS EDITED", [
        (f'$ pilot latency --samples {args["samples"]} --period-us {args["period_us"]} --timeout {args["timeout"]}', INK),
        ("$ pilot stop     [after latency completed; receipt: stopped=true]", TEAL),
    ], y=282)
    frame.box(96, 476, 1258, 812)
    frame.label(130, 504, "RECORDED HISTOGRAM  /  SAMPLES")
    groups = latency["histogram"]
    if [bucket["upper_us"] for bucket in groups[-3:]] != [250, 500, None]:
        raise ValueError("Expected the recorded E02 histogram boundaries")
    bands = [("Below 250 µs", sum(bucket["count"] for bucket in groups[:-2])),
             ("250 to <500 µs", groups[-2]["count"]), ("500 µs and above", groups[-1]["count"])]
    if sum(count for _, count in bands) != latency["samples"]:
        raise ValueError("Histogram count does not match E02 sample count")
    for i, (label, count) in enumerate(bands):
        y = 568 + i * 73
        frame.text(130, y + 3, label, 29, INK)
        frame.d.rounded_rectangle((429, y, 1134, y + 37), radius=7, fill="#203550")
        if count:
            frame.d.rounded_rectangle((429, y, 429 + round(705 * count / latency["samples"]), y + 37),
                                      radius=4, fill=TEAL)
        frame.text(1150, y + 3, str(count), 30, TEAL, "bold", 1230)
    frame.card(1278, 476, 1824, "MEDIAN ERROR", f'{latency["p50_us"]:,.3f} µs',
               "Requested period 1,000 µs")
    frame.card(1278, 656, 1824, "99TH PERCENTILE", f'{latency["p99_us"]:,.3f} µs',
               "This emulated run", AMBER)
    yield 23, frame

    frame = Frame(8, "E03 / REFERENCE APPLICATION", "A real QNX resource manager.",
                  "Sensor Actor boots in its own image with direct QEMU.",
                  ("QNX publishes /dev/sensor0. The boot script launches its own client.",
                   "The requested 1,000 Hz was not sustained under emulation."),
                  "E03  /  serial.txt  +  metrics.json  /  images/sensor-actor.build")
    frame.terminal("RECORDED GUEST SERIAL  /  EXCERPT", [
        (excerpt(actor_serial, "sensor-actor: attached").split(" (clock period", 1)[0], TEAL),
        (excerpt(actor_serial, "Starting the Sensor Actor client"), TEAL),
    ])
    frame.card(96, 552, 660, "RESOURCE MANAGER", f'{actor["samples"]:,}', "Server samples")
    frame.card(678, 552, 1242, "CLIENT", f'{actor["read_calls"]:,}', "Read calls")
    frame.card(1260, 552, 1824, "TIMER", f'{actor["missed_ticks"]:,}', "Missed ticks", AMBER)
    yield 21, frame

    mcp = read_json(E04 / "evidence.json")
    calls = {call["tool"]: call for call in mcp["calls"]}
    call = calls["qnx_run"]
    request = call["arguments"]
    result = call["result"]
    mcp_latency = calls["qnx_latency"]["result"]
    frame = Frame(9, "E04 / MCP CLIENT", "The same tools through MCP.",
                  "A separate recorded MCP stdio session exercised the real QNX workflow.",
                  ("The client called qnx_run and got a serial-channel exit status of zero.",
                   "It then measured 100 intervals and stopped its managed VM."),
                  "E04  /  transcript.md  +  evidence.json  /  RECORDED MCP CLIENT")
    frame.terminal(f'RECORDED MCP REQUEST + RESPONSE EXCERPTS  /  {call["elapsed_seconds"]:.0f} s WAIT EDITED', [
        ('tools/call  →  "qnx_run"', INK),
        ("  " + json.dumps(request), INK),
        ("structuredContent  ←  selected result fields", BLUE),
        *field_lines(result, ("guest_channel", "exit_code")),
    ])
    frame.card(96, 657, 927, "QNX_LATENCY  /  SEPARATE CALL",
               f'{mcp_latency["samples"]} samples', "Recorded MCP result")
    frame.card(950, 657, 1824, "QNX_STOP  /  RECORDED RESULT",
               "VM stopped", f'stopped: {json.dumps(calls["qnx_stop"]["result"]["stopped"])}')
    yield 20, frame

    frame = Frame(10, "CODELAB / IMPACT", "Give the next engineer a head start.",
                  "A guided path from a first QNX boot to interpreting timing data.",
                  ("Catch build and startup failures before booking time on a target board.",
                   "Follow the nine-step codelab to build, boot and measure."),
                  "QNX PILOT  /  codelab/README.md  /  experiments/")
    frame.box(96, 365, 1824, 732)
    for i, (name, title) in enumerate([("01—04", "Boot QNX and package an image"),
                                        ("05—06", "Run a resource manager and read jitter"),
                                        ("07—09", "Connect an agent and diagnose failures")]):
        frame.text(134, 412 + i * 95, name, 35, TEAL, "mono")
        frame.text(367, 410 + i * 95, title, 47, INK, "bold")
    yield 10, frame


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    frames = OUTPUT / "qnx-pilot-frames"
    frames.mkdir(exist_ok=True)
    manifest = []
    total = 0
    for index, (duration, frame) in enumerate(scenes(), start=1):
        name = f"scene-{index:02}.png"
        frame.image.save(frames / name)
        manifest.extend((f"file '{name}'", f"duration {duration}"))
        total += duration
    manifest.append(f"file '{name}'")
    (frames / "timeline.ffconcat").write_text("ffconcat version 1.0\n" + "\n".join(manifest) + "\n")
    if not 0 < total < 180:
        raise ValueError(f"Demo runtime out of range: {total}s")
    draft = OUTPUT / "qnx-pilot-judge-demo-rendering.mp4"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
        "-f", "concat", "-safe", "1", "-i", str(frames / "timeline.ffconcat"),
        "-vf", "fps=30", "-t", str(total), "-an", "-c:v", "libx264",
        "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(draft),
    ], check=True)
    draft.replace(OUTPUT / "qnx-pilot-judge-demo.mp4")


if __name__ == "__main__":
    main()
