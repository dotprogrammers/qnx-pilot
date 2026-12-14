"""Extract publication-safe results from an ordered set of local Pilot receipts."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from qnx_pilot.latency import parse_probe

STEPS = ("build", "mkifs", "boot", "deploy", "run", "latency")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def collect(paths):
    require(len(paths) == len(STEPS), "Expected six receipts in order: " + ", ".join(STEPS))
    records = []
    data = {}
    previous = ""
    for step, path in zip(STEPS, paths):
        raw = Path(path).read_bytes()
        doc = json.loads(raw)
        r = doc["result"]
        require(doc["mode"] == r["backend"] == "ssh" and r["simulated"] is False and
                r["dry_run"] is False and r["tool"] == step and r["ok"] is True, f"Not live: {step}")
        require(previous <= doc["started_at"] <= doc["finished_at"], "Receipts out of order")
        previous = doc["finished_at"]
        require(doc["commands"][-1]["exit_code"] == 0, f"Failed final command: {step}")
        versions = doc["commands"][-1].get("observed_versions", {})
        if step in ("deploy", "run", "latency"):
            require("QNX 8.0.0" in versions.get("guest", []) and r["data"]["guest_channel"] == "serial",
                    f"Unverified guest or channel: {step}")
        data[step] = r["data"]
        records.append(dict(tool=step, started_at=doc["started_at"], finished_at=previous,
                            receipt_sha256=hashlib.sha256(raw).hexdigest(), mode=doc["mode"],
                            arguments=doc["arguments"], guest=versions.get("guest", [])))
        if step == "boot":
            require(data[step]["serial_ready"] and not data[step]["reused"], "Need a fresh shell")
            snapshot = (ROOT / doc["serial_snapshot"]).read_text().split("QNX_PILOT_CONSOLE_READY")
            require(len(snapshot) == 2, "Missing or ambiguous console marker")
            serial = "\n".join(line.rstrip() for line in snapshot[0].splitlines()).strip() + "\n" + "QNX_PILOT_CONSOLE_READY\n"
    require(data["build"]["artifact"] == data["deploy"]["artifact"], "Different executable")
    require(data["mkifs"]["artifact"] == data["boot"]["ifs"], "Different image")
    require(data["deploy"]["name"] == data["run"]["name"] == data["latency"]["probe"], "Different probe")
    require(data["run"]["exit_code"] == 0, "Execution failed")
    parse_probe(data["run"]["stdout"], 100, 1000)
    stats = data["latency"]
    parse_probe("QNX_PILOT_LATENCY " + json.dumps(stats), 100, 1000)
    metrics = {key: value for key, value in stats.items() if type(value) in (int, float)}
    metrics["serial_ready"] = 1
    for name, value in {"metrics.json": metrics, "steps.json": records, "latency.json": stats,
                        "serial.txt": serial, "run.txt": data["run"]["stdout"].strip() + "\n"}.items():
        tmp = HERE / (name + ".new")
        tmp.write_text(value if isinstance(value, str) else json.dumps(value, indent=2) + "\n")
        tmp.replace(HERE / name)
    print(metrics)


if __name__ == "__main__":
    collect(sys.argv[1:])
