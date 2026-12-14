"""Recheck the published records offline. No SDP, host connection or private wire needed."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from qnx_pilot.latency import PROBE_PREFIX, parse_probe


ROOT = Path(__file__).resolve().parents[1]
MCP = ROOT / "experiments/e04-live-mcp"
SENSOR = ROOT / "experiments/e05-sensor-actor"


class PublicExampleTests(unittest.TestCase):
    def test_mcp_transcript_matches_recorded_calls_and_timing(self):
        evidence = json.loads((MCP / "evidence.json").read_text())
        metrics = json.loads((MCP / "metrics.json").read_text())
        calls = evidence["calls"]
        transcript = (MCP / "transcript.md").read_text()
        blocks = [json.loads(body) for body in re.findall(r"```json\n(.*?)\n```", transcript, re.S)]
        steps = "doctor build mkifs boot deploy run latency stop".split()
        self.assertEqual([call["tool"] for call in calls], ["qnx_" + step for step in steps])
        self.assertEqual(len(blocks), 2 * len(steps))
        self.assertEqual((evidence["backend"], evidence["simulated"], evidence["dry_run"]), ("ssh", False, False))
        for step, call, request, result in zip(steps, calls, blocks[::2], blocks[1::2], strict=True):
            with self.subTest(step=step):
                self.assertEqual(request, {"jsonrpc": "2.0", "id": call["id"], "method": "tools/call",
                                           "params": {"name": call["tool"], "arguments": call["arguments"]}})
                self.assertEqual(result, call["result"])
                self.assertEqual(metrics[step + "_seconds"], call["elapsed_seconds"])
                self.assertRegex(call["receipt_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(metrics["experiment_seconds"], round(sum(c["elapsed_seconds"] for c in calls), 3))
        self.assertTrue(calls[4]["result"]["checksum_gate_passed"])
        self.assertEqual(calls[5]["result"]["exit_code"], 0)
        self.assertTrue(calls[7]["result"]["stopped"])
        latency = calls[6]["result"]
        for probe in (evidence["boot_serial"]["embedded_probe"], calls[5]["result"]["probe"], latency):
            parse_probe(PROBE_PREFIX + json.dumps(probe), 100, 1000)
        for key in ("samples", "period_us", "min_us", "mean_us", "p50_us", "p90_us", "p99_us", "max_us"):
            self.assertEqual(metrics["latency_" + key], latency[key])

    def test_sensor_metrics_match_guest_serial_output(self):
        metrics = json.loads((SENSOR / "metrics.json").read_text())
        serial = (SENSOR / "serial.txt").read_text()
        records = [json.loads(line) for line in serial.splitlines() if line.startswith("{")]
        self.assertEqual([m["mode"] for m in metrics], ["ionotify", "poll"])
        for expected, actual in zip(metrics, records, strict=True):
            with self.subTest(mode=expected["mode"]):
                for key in ("rate_hz", "clock_period_ns", "samples", "windows", "missed_ticks", "stale_pulses",
                            "read_calls", "samples_read", "window_pulses_received", "client_sequence_gaps"):
                    self.assertEqual(expected[key], actual[key], key)
                self.assertEqual(sum(actual["latency_histogram"]), expected["server_histogram_total"])
                self.assertEqual(expected["server_histogram_total"], actual["samples"])
                intervals = sum(actual["client_interarrival_jitter_ns"]["histogram"])
                self.assertEqual(intervals, expected["client_intervals"])
                self.assertEqual(intervals, actual["samples_read"] - 1)
        match = re.search(r"short-read regression passed: seq (\d+), (\d+)", serial)
        self.assertIsNotNone(match)
        self.assertEqual(int(match[2]), int(match[1]) + 1)

    def test_live_cli_recording_matches_filtered_guest_results(self):
        folder = ROOT / "experiments/e06-live-cli"
        evidence = json.loads((folder / "evidence.json").read_bytes())
        cast = (folder / "live.cast").read_bytes()
        text = (folder / "transcript.txt").read_bytes()
        self.assertEqual(hashlib.sha256(cast).hexdigest(), evidence["terminal_sha256"])
        self.assertEqual(hashlib.sha256(text).hexdigest(), evidence["transcript_sha256"])
        header, *events = map(json.loads, cast.splitlines())
        self.assertEqual(header["version"], 2)
        self.assertNotIn("env", header)
        self.assertTrue(all(kind == "o" for _, kind, _ in events))
        offsets = [event[0] for event in events]
        self.assertEqual(offsets, sorted(offsets))
        self.assertAlmostEqual(offsets[-1] - offsets[0], evidence["elapsed_seconds"], delta=0.1)
        output = "".join(event[2] for event in events).replace("\r\n", "\n")
        self.assertEqual(output.encode(), text)
        self.assertIn("Guest: QNX 8.0.0  |  channel: serial  |  exit: 0", output)
        self.assertTrue(evidence["managed_vm_stopped"] and evidence["checksum_gate_passed"])
        stats = parse_probe(PROBE_PREFIX + json.dumps(evidence["statistics"]), 100, 1000)
        for percentile in ("p50", "p90", "p99"):
            self.assertIn(f"{percentile} {stats[percentile + '_us']:,.3f}", output)

    def test_challenge_matches_the_published_records(self):
        from codelab.build import starter_challenge, verify_challenge

        verify_challenge(ROOT / "experiments")
        challenge = starter_challenge()
        page = (ROOT / "codelab/docs/index.html").read_text(encoding="utf-8")
        self.assertIn(challenge, page)
        self.assertIn("Guest: QNX 8.0.0  |  channel: serial  |  exit: 0", challenge)
        self.assertIn("500 µs or more</th><td>99</td>", challenge)
        self.assertEqual(challenge.count('name="board-choice"'), 3)

    def test_tutorial_rebuilds_from_source(self):
        source = ROOT / "codelab"
        with tempfile.TemporaryDirectory() as tmp:
            for file in [source / "build.py", *source.glob("*.md")]:
                shutil.copyfile(file, Path(tmp, file.name))
            subprocess.run([sys.executable, "build.py"], cwd=tmp, check=True, stdout=subprocess.PIPE)
            page = Path(tmp, "docs/index.html").read_bytes()
            self.assertEqual(page.count(b'<section class="step"'), 9)
            self.assertEqual(page, (source / "docs/index.html").read_bytes())
