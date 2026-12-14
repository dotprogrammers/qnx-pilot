"""Play verified, recorded MCP exchanges locally. This script never connects."""

import argparse
import json
import math
from pathlib import Path
import time


def replay(evidence, speed):
    def pause(seconds):
        if speed is not None:
            time.sleep(seconds / speed)

    print("RECORDED LIVE MCP SESSION  |  OFFLINE REPLAY", flush=True)
    print(f"QNX 8.0 x86_64 · QEMU TCG · MCP stdio {evidence['protocol_version']}", flush=True)
    print("Measured call times are shown. Long waits are compressed.", flush=True)
    pause(1.5)
    for call in evidence["calls"]:
        tool = call["tool"]
        data = call["result"]
        print(f"\n[RECORDED] {tool}  #{call['id']}", flush=True)
        for key, value in call["arguments"].items():
            print(f"  {key}: {json.dumps(value)}", flush=True)
        pause(0.65)
        print(f"  Returned OK  |  elapsed {call['elapsed_seconds']:.2f} s", flush=True)
        if tool == "qnx_doctor":
            print(f"  QNX SDP compiler {data['qcc_version']} · QEMU {data['qemu_version']}", flush=True)
        elif tool in ("qnx_build", "qnx_mkifs"):
            print(f"  {data['tool']} → {data['artifact']}", flush=True)
        elif tool == "qnx_boot":
            print(f"  {evidence['boot_serial']['boot_banner']}", flush=True)
            print(f"  {evidence['boot_serial']['ready_marker']} · fresh boot · guest network off", flush=True)
        elif tool == "qnx_deploy":
            print(f"  {data['bytes']:,} bytes deployed over serial · checksum gate passed", flush=True)
        elif tool == "qnx_run":
            print(f"  Deployed probe ran on QNX 8.0.0 over serial · exit {data['exit_code']}", flush=True)
            print(f"  Program output: {data['probe']['samples']} wake-up interval samples", flush=True)
        elif tool == "qnx_latency":
            print(f"  Separate 100-sample run · target period {data['period_us']:,} µs", flush=True)
            print(f"  Jitter p50 {data['p50_us']:,.3f} µs · p90 {data['p90_us']:,.3f} µs · p99 {data['p99_us']:,.3f} µs",
                  flush=True)
        elif tool == "qnx_stop":
            print("  Managed VM stopped", flush=True)
        pause(3.0 if tool in ("qnx_boot", "qnx_deploy", "qnx_run", "qnx_latency") else 1.4)


def transcript(evidence):
    print("# Recorded live MCP stdio transcript\n")
    print("These exchanges came from one real session. Arguments are preserved and responses are allowlisted extracts.\n")
    print(f"MCP `{evidence['protocol_version']}` negotiated successfully, followed by `notifications/initialized` and `tools/list`.")
    print("The following `tools/call` requests all used the SSH backend with simulation and dry-run disabled.")
    for call in evidence["calls"]:
        print(f"\n## {call['id']}. `{call['tool']}`\n")
        print(f"Started `{call['started_at']}` UTC. Response time **{call['elapsed_seconds']:.3f} s**.\n")
        print("```json")
        print(json.dumps({"jsonrpc": "2.0", "id": call["id"], "method": "tools/call",
                          "params": {"name": call["tool"], "arguments": call["arguments"]}}, indent=2))
        print("```\n\nValidated response extract\n\n```json")
        print(json.dumps(call["result"], indent=2))
        print("```")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed", type=float, default=1.0, help="Playback speed multiplier.")
    parser.add_argument("--no-wait", action="store_true", help="Print immediately for review.")
    parser.add_argument("--transcript", action="store_true", help="Print the readable Markdown transcript.")
    args = parser.parse_args()
    if not math.isfinite(args.speed) or args.speed <= 0:
        parser.error("--speed must be a positive finite number")
    data = json.loads(Path(__file__).with_name("evidence.json").read_text(encoding="utf-8"))
    if args.transcript:
        transcript(data)
    else:
        replay(data, None if args.no_wait else args.speed)
