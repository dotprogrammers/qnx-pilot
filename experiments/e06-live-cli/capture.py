"""Capture one fresh Pilot CLI run in an isolated PTY. Requires a configured build host."""

import argparse
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import shlex
import struct
import subprocess
import sys
import termios
import time
from datetime import datetime, timezone
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from qnx_pilot.core import Workspace
from qnx_pilot.latency import parse_probe
from qnx_pilot.ssh import SshBackend, SshConfig

EXECUTABLE = "build/clockcycles-probe"
IFS = "build/minimal.ifs"
PREFIX = ["python3.11", "-m", "qnx_pilot", "--backend", "ssh"]
RUN = [*PREFIX, "run", "--name", "clockcycles-probe", "--arg", "100", "--arg", "1000", "--timeout", "60"]
CHECK_IDLE = r"""
for file in /proc/[0-9]*/cmdline; do
    test -r "$file" || continue
    executable=$(tr '\0' '\n' < "$file" | head -n 1) || continue
    case "$executable" in
        *qemu-system-x86_64)
            if grep -zq '/\.qnx-pilot/vm/qemu\.pid$' "$file"; then exit 75; fi
            ;;
    esac
done
"""


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def invoke(argv):
    begin = time.monotonic()
    subprocess_result = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, timeout=240)
    elapsed = round(time.monotonic() - begin, 3)
    result = json.loads(subprocess_result.stdout)
    document = (ROOT / result["evidence"]).read_bytes()
    receipt = json.loads(document)
    require(receipt["result"] == result and result["backend"] == "ssh" and not result["simulated"] and
            not result["dry_run"] and result["ok"] and subprocess_result.returncode == 0, "Pilot receipt failed")
    return result["data"], receipt, sha(document), elapsed


def live_filter(private):
    print("LIVE QNX PILOT CLI  |  isolated terminal", flush=True)
    print("$ " + shlex.join(RUN), flush=True)
    data, receipt, digest, elapsed = invoke(RUN)
    final = receipt["commands"][-1]
    releases = final["observed_versions"]["guest"]
    require(releases == ["QNX 8.0.0"] and final["exit_code"] == 0 and data["guest_channel"] == "serial" and
            data["exit_code"] == 0, "Unexpected live guest result")
    stats = parse_probe(data["stdout"], 100, 1000)
    verified = {"guest_release": releases[0], "guest_channel": data["guest_channel"], "exit_code": data["exit_code"],
                "statistics": stats, "elapsed_seconds": elapsed, "receipt_sha256": digest,
                "received_at_utc": utc()}
    private.write_text(json.dumps(verified), encoding="utf-8")
    print(f"Guest: {releases[0]}  |  channel: {data['guest_channel']}  |  exit: {data['exit_code']}", flush=True)
    print(f"Wake-up intervals: {stats['samples']} samples  |  requested period: {stats['period_us']:,} us", flush=True)
    print("Absolute interval error (us):", flush=True)
    print(f"  p50 {stats['p50_us']:,.3f}  |  p90 {stats['p90_us']:,.3f}  |  p99 {stats['p99_us']:,.3f}", flush=True)
    print(f"Observed CLI elapsed: {elapsed:.3f} s", flush=True)


def record(private):
    master, slave = pty.openpty()
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 96, 0, 0))
        start_utc = utc()
        start = time.monotonic()
        with subprocess.Popen([sys.executable, str(__file__), "--live-filter", str(private)], cwd=ROOT,
                              stdin=subprocess.DEVNULL, stdout=slave, stderr=subprocess.DEVNULL) as child:
            os.close(slave)
            slave = None
            captured = bytearray()
            events = []
            while True:
                try:
                    chunk = os.read(master, 8192)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                events.append([round(time.monotonic() - start, 6), "o", chunk.decode("ascii")])
                captured.extend(chunk)
            require(child.wait() == 0, "Live filter failed")
    finally:
        os.close(master)
        if slave is not None:
            os.close(slave)
    result = json.loads(private.read_text())
    header = {"version": 2, "width": 96, "height": 24, "timestamp": int(datetime.fromisoformat(start_utc).timestamp()),
              "title": "Live QNX Pilot CLI on QNX 8.0"}
    terminal = "\n".join(json.dumps(event) for event in [header, *events]) + "\n"
    transcript = captured.decode("ascii").replace("\r\n", "\n")
    require(transcript.count("$ " + shlex.join(RUN)) == 1 and
            f"Observed CLI elapsed: {result['elapsed_seconds']:.3f} s" in transcript,
            "Visible terminal content differs from live result")
    result.update(started_at_utc=start_utc, first_output_offset_seconds=events[0][0],
                  last_output_offset_seconds=events[-1][0], terminal_sha256=sha(terminal.encode()),
                  transcript_sha256=sha(transcript.encode()))
    return terminal, transcript, result


def capture(output):
    require(not any((output / filename).exists() for filename in ("live.cast", "transcript.txt", "evidence.json")),
            "Capture files already exist. Choose a new output directory.")
    require(os.getenv("QNX_PILOT_HOST") and os.getenv("QNX_PILOT_CONTAINER"),
            "Set the authorized QNX build host and container first")
    config = SshConfig.from_environment()
    backend = SshBackend(Workspace(ROOT), config)
    backend.remote(CHECK_IDLE, toolchain=True)
    identifier = "e06-" + uuid4().hex[:12]
    remote = f"build/{identifier}"
    container_root = f"{config.container_root}/{remote}"
    backend.remote(f"mkdir -- {shlex.quote(container_root)}", toolchain=True)
    os.environ.update(QNX_PILOT_CONTAINER_ROOT=container_root,
                      QNX_PILOT_REMOTE_ROOT=f"{config.root}/{remote}",
                      QNX_PILOT_SDP_ENV=config.sdp_env)
    local = ROOT / ".qnx-pilot" / identifier
    local.mkdir(mode=0o700, parents=True)
    receipts = {}

    def tool(name, *arguments):
        data, receipt, digest, elapsed = invoke([*PREFIX, name, *arguments])
        receipts[name] = {"sha256": digest, "elapsed_seconds": elapsed}
        print(f"{name} verified", flush=True)
        return data, receipt

    boot_attempted = False
    try:
        tool("build", "--source", "qnx_pilot/examples/clockcycles_probe.c", "--output", EXECUTABLE)
        tool("mkifs", "--buildfile", "qnx_pilot/examples/minimal-x86_64.build", "--output", IFS)
        backend.remote(CHECK_IDLE, toolchain=True)
        boot_attempted = True
        boot, _ = tool("boot", "--ifs", IFS, "--guest-ssh", "off", "--wait", "60",
                       "--serial-marker", "QNX_PILOT_CONSOLE_READY")
        require(boot["reused"] is False and boot["guest_ssh"] is False and boot["serial_ready"] and
                boot["serial_marker_seen"], "No fresh serial console")
        deployed, receipt = tool("deploy", "--artifact", EXECUTABLE)
        last = receipt["commands"][-1]
        count = json.loads(last["stdout"])["bytes"]
        require(deployed["guest_channel"] == "serial" and count > 0 and last["exit_code"] == 0 and
                any("sha1sum" in line and "Serial transfer checksum mismatch." in line
                    for line in last["observed_commands"]), "No checksum-verified serial transfer")
        terminal, transcript, result = record(local / "run.json")
    finally:
        if boot_attempted:
            stopped, _ = tool("stop")
            require(stopped["stopped"], "This capture did not observe VM teardown")
    result.update(artifact_bytes=count, checksum_gate_passed=True, fresh_boot=True, guest_network=False,
                  managed_vm_stopped=True, setup_and_teardown=receipts)
    output.mkdir(parents=True, exist_ok=True)
    for name, content in (("live.cast", terminal), ("transcript.txt", transcript),
                          ("evidence.json", json.dumps(result, indent=2) + "\n")):
        with (output / name).open("x", encoding="utf-8") as handle:
            handle.write(content)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--live-filter":
        try:
            live_filter(Path(sys.argv[2]))
        except Exception as exc:
            Path(sys.argv[2]).with_suffix(".error").write_text(type(exc).__name__, encoding="utf-8")
            sys.exit(1)
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--output", type=Path, default=HERE)
        capture(parser.parse_args().output)
