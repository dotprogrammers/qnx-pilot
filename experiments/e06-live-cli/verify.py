"""Verify the recorded terminal against private Pilot receipts without connecting."""

import json

from capture import EXECUTABLE, HERE, IFS, ROOT, RUN, parse_probe, require, sha, shlex


def verify():
    evidence = json.loads((HERE / "evidence.json").read_text())
    records = {name: item["sha256"] for name, item in evidence["setup_and_teardown"].items()}
    records["run"] = evidence["receipt_sha256"]
    by_digest = {checksum: name for name, checksum in records.items()}
    receipts = {}
    for path in (ROOT / ".qnx-pilot/evidence").glob("*.json"):
        raw = path.read_bytes()
        if (name := by_digest.get(sha(raw))) is not None:
            receipt = json.loads(raw)
            result = receipt["result"]
            require(receipt["mode"] == "ssh" and result["ok"] and result["tool"] == name and
                    not result["simulated"] and not result["dry_run"], f"Non-live receipt: {name}")
            receipts[name] = receipt
    require(receipts.keys() == records.keys(), "Private receipts missing or changed")
    boot = receipts["boot"]["result"]["data"]
    launch = receipts["boot"]["commands"][0]["observed_commands"]
    require(boot["reused"] is False and boot["serial_ready"] and boot["image"] is None and boot["ifs"] == IFS and
            any("-kernel" in line and "-nic none" in line for line in launch) and
            boot["guest_ssh"] is False and evidence["fresh_boot"] and not evidence["guest_network"],
            "Fresh network-off boot is unverified")
    require(receipts["build"]["result"]["data"]["artifact"] ==
            receipts["deploy"]["result"]["data"]["artifact"] == EXECUTABLE and
            receipts["mkifs"]["result"]["data"]["artifact"] == IFS, "Build and deployment do not share artifacts")
    transfer = receipts["deploy"]["commands"][-1]
    require(transfer["exit_code"] == 0 and json.loads(transfer["stdout"])["bytes"] == evidence["artifact_bytes"] and
            evidence["checksum_gate_passed"] and
            any("sha1sum" in item and "Serial transfer checksum mismatch." in item for item in transfer["observed_commands"]),
            "Transfer or checksum evidence differs")
    run = receipts["run"]
    data = run["result"]["data"]
    require(run["arguments"] == {"name": "clockcycles-probe", "args": ["100", "1000"], "timeout": 60} and
            data["guest_channel"] == evidence["guest_channel"] == "serial" and
            data["exit_code"] == evidence["exit_code"] == 0 and
            run["commands"][-1]["observed_versions"]["guest"] == [evidence["guest_release"]] and
            parse_probe(data["stdout"], 100, 1000) == evidence["statistics"], "Displayed result differs from receipt")
    require(receipts["stop"]["result"]["data"]["stopped"] and evidence["managed_vm_stopped"],
            "Teardown is unverified")
    cast = (HERE / "live.cast").read_bytes()
    text = (HERE / "transcript.txt").read_bytes()
    require(sha(cast) == evidence["terminal_sha256"] and sha(text) == evidence["transcript_sha256"], "Recording hash mismatch")
    header, *events = map(json.loads, cast.splitlines())
    timestamps = [event[0] for event in events]
    require(header["version"] == 2 and timestamps == sorted(timestamps) and len(events) >= 2, "Invalid PTY timing")
    require(all(event[1] == "o" for event in events), "Unexpected recorded input")
    require("".join(event[2] for event in events).replace("\r\n", "\n").encode() == text, "Transcript differs from PTY")
    stats = evidence["statistics"]
    expected = (
        "LIVE QNX PILOT CLI  |  isolated terminal",
        "$ " + shlex.join(RUN),
        f"Guest: {evidence['guest_release']}  |  channel: serial  |  exit: 0",
        "Wake-up intervals: 100 samples  |  requested period: 1,000 us",
        "Absolute interval error (us):",
        f"  p50 {stats['p50_us']:,.3f}  |  p90 {stats['p90_us']:,.3f}  |  p99 {stats['p99_us']:,.3f}",
        f"Observed CLI elapsed: {evidence['elapsed_seconds']:.3f} s",
    )
    require(list(expected) == text.decode().splitlines(), "Visible terminal values differ from receipts")
    require(abs(timestamps[-1] - timestamps[0] - evidence["elapsed_seconds"]) < 2, "Unexpected timing discontinuity")
    print("Six live receipts, terminal output, timing and teardown verified.")


if __name__ == "__main__":
    verify()
