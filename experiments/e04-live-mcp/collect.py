"""Validate private MCP wire/receipts and produce allowlisted public extracts."""

import hashlib
import json
import re
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from qnx_pilot.latency import PROBE_PREFIX, parse_probe


PROBE = "clockcycles-probe"
ARTIFACT = f"build/{PROBE}"
IFS = "build/minimal.ifs"
MARKER = "QNX_PILOT_CONSOLE_READY"
STEPS = {
    "doctor": {},
    "build": {"sources": ["qnx_pilot/examples/clockcycles_probe.c"], "output": ARTIFACT},
    "mkifs": {"buildfile": "qnx_pilot/examples/minimal-x86_64.build", "output": IFS},
    "boot": {"ifs": IFS, "guest_ssh": "off", "wait": 60, "serial_marker": MARKER},
    "deploy": {"artifact": ARTIFACT},
    "run": {"name": PROBE, "args": ["100", "1000"], "timeout": 60},
    "latency": {"name": PROBE, "samples": 100, "period_us": 1000, "timeout": 60},
    "stop": {},
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def receipt_file(relative):
    evidence = (ROOT / ".qnx-pilot/evidence").resolve()
    path = (ROOT / relative).resolve(strict=True)
    require(path.parent == evidence, "Unexpected receipt path")
    return path.read_bytes()


def pack_probe(stats):
    return parse_probe(PROBE_PREFIX + json.dumps(stats), 100, 1000)


def collect(wire, source_tree):
    require(re.fullmatch(r"[0-9a-f]{40}", source_tree), "Expected Pilot Git tree ID")
    raw = wire.read_bytes()
    entries = [json.loads(line) for line in raw.splitlines()]
    require([entry["request"]["method"] for entry in entries] ==
            ["initialize", "notifications/initialized", "tools/list"] + ["tools/call"] * len(STEPS),
            "Unexpected MCP message sequence")
    handshake, notification, discovery, *calls = entries
    discovered = discovery["response"]["result"]["tools"]
    protocol = handshake["response"]["result"]["protocolVersion"]
    require(protocol == "2025-11-25" and notification["response"] is None and
            {item["name"] for item in discovered}.issuperset(f"qnx_{step}" for step in STEPS),
            "Unexpected initialization or discovery result")

    records, serial, versions = [], {}, {}
    previous = ""
    for step, entry in zip(STEPS, calls):
        request = entry["request"]
        reply = entry["response"]
        arguments = STEPS[step]
        require(request["params"] == {"name": f"qnx_{step}", "arguments": arguments} and
                reply["id"] == request["id"] and reply["result"]["isError"] is False,
                f"Unexpected MCP exchange for {step}")
        result = reply["result"]["structuredContent"]
        require(json.loads(reply["result"]["content"][0]["text"]) == result, f"MCP content mismatch for {step}")
        raw_receipt = receipt_file(result["evidence"])
        receipt = json.loads(raw_receipt)
        require(receipt["mode"] == result["backend"] == "ssh" and result["simulated"] is False and
                result["dry_run"] is False and result["tool"] == step and result["ok"] is True and
                receipt["result"] == result and receipt["arguments"] == arguments, f"Invalid receipt for {step}")
        require(previous <= receipt["started_at"] <= receipt["finished_at"], "Receipts out of order")
        previous = receipt["finished_at"]
        final = receipt["commands"][-1]
        exits = [command["exit_code"] for command in receipt["commands"]]
        expected = {
            "doctor": [0, 76],
            "boot": [0, 0],
            "deploy": [76, 0],
            "run": [76, 0],
            "latency": [76, 0],
        }
        require(exits == expected.get(step, [0]), f"Unexpected transport status for {step}")
        data = result["data"]

        if step in ("deploy", "run", "latency"):
            require(final["observed_versions"]["guest"] == ["QNX 8.0.0"] and data["guest_channel"] == "serial",
                    f"Unverified QNX guest for {step}")
            versions["guest"] = "QNX 8.0.0"
        if step == "doctor":
            require(data["ready"] and all(data["checks"][key] for key in ("qcc_x86_64", "mkifs", "qemu")),
                    "Build host is unready")
            observed = receipt["commands"][0]["observed_versions"]
            versions["qcc"] = re.search(r"Toolchain:\s+([0-9.]+)\s+Version:\s+gcc_ntox86_64", observed["qcc"][0]).group(1)
            versions["qemu"] = re.match(r"QEMU emulator version ([0-9.]+)", observed["qemu"][0]).group(1)
            public = {"ready": True, "qcc_version": versions["qcc"], "qemu_version": versions["qemu"]}
        elif step in ("build", "mkifs"):
            executable = "qcc -Vgcc_ntox86_64" if step == "build" else "mkifs -v"
            path = ARTIFACT if step == "build" else IFS
            require(data["artifact"] == path and any(executable in line for line in final["observed_commands"]),
                    f"Missing invocation or output for {step}")
            public = {"artifact": path, "tool": executable}
        elif step == "boot":
            launch = receipt["commands"][0]["observed_commands"]
            require(data["image"] is None and data["ifs"] == IFS and data["reused"] is False and
                    data["guest_ssh"] is False and data["serial_ready"] and data["serial_marker_seen"] and
                    any(all(fragment in line for fragment in ("qemu-system-x86_64", "-accel tcg", "-kernel", "-nic none"))
                        for line in launch), "Missing fresh standalone QEMU boot")
            snapshot = receipt_file(receipt["serial_snapshot"]).decode()
            require(MARKER in snapshot and "QNX Pilot 8.0 x86_64 serial IFS" in snapshot,
                    "Missing serial boot and console markers")
            serial = {"boot_banner": "QNX Pilot 8.0 x86_64 serial IFS",
                      "embedded_probe": parse_probe(snapshot, 100, 1000), "ready_marker": MARKER}
            public = {"ifs": IFS, "fresh_vm": True, "guest_network": False, "serial_ready": True}
        elif step == "deploy":
            transfer = json.loads(final["stdout"])
            require(data["artifact"] == ARTIFACT and type(transfer["bytes"]) is int and transfer["bytes"] > 0 and
                    any("Serial transfer checksum mismatch." in line and "sha1sum" in line
                        for line in final["observed_commands"]), "Missing checksum-gated serial transfer evidence")
            public = {"guest_channel": "serial", "bytes": transfer["bytes"], "checksum_gate_passed": True}
        elif step == "run":
            require(data["name"] == PROBE and data["exit_code"] == 0, "Deployed probe failed")
            public = {"guest_channel": "serial", "exit_code": 0, "probe": parse_probe(data["stdout"], 100, 1000)}
        elif step == "latency":
            require(data["probe"] == PROBE, "Unexpected latency probe")
            public = {"guest_channel": "serial", **pack_probe(data)}
        else:
            require(data["stopped"] is True and any("kill " in line for line in final["observed_commands"]),
                    "Managed VM teardown not observed")
            public = {"stopped": True}

        records.append({"id": request["id"], "tool": f"qnx_{step}", "arguments": arguments, "transport_exit_codes": exits,
                        "started_at": entry["started_at"], "elapsed_seconds": entry["elapsed_seconds"],
                        "receipt_sha256": digest(raw_receipt), "result": public})

    evidence = {"capture": "Recorded live MCP stdio session", "backend": "ssh", "simulated": False, "dry_run": False,
                "protocol_version": protocol, "pilot_source_tree": source_tree, "wire_sha256": digest(raw),
                "toolchain": versions, "boot_serial": serial, "calls": records}
    metrics = {record["tool"].removeprefix("qnx_") + "_seconds": record["elapsed_seconds"] for record in records}
    metrics.update(experiment_seconds=round(sum(metrics.values()), 3), transferred_bytes=records[4]["result"]["bytes"],
                   run_exit_code=records[5]["result"]["exit_code"], fresh_boot_observed=1, vm_stop_observed=1)
    metrics.update({f"latency_{key}": value for key, value in records[6]["result"].items() if type(value) in (int, float)})
    for name, data in (("evidence.json", evidence), ("metrics.json", metrics)):
        scratch = HERE / (name + ".new")
        scratch.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        scratch.replace(HERE / name)


if __name__ == "__main__":
    collect(Path(sys.argv[1]), sys.argv[2])
