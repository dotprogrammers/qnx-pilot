import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from qnx_pilot.core import TARGET, Pilot, PilotError, Workspace
from qnx_pilot.latency import BIN_UPPER_US, PROBE_PREFIX, parse_probe, summarize
from qnx_pilot.sim import SIM_EXECUTABLE, SIM_IFS, SIM_KEV, SimBackend


class SimWorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "src").mkdir()
        (self.root / "src/probe.c").write_text("int main(void) { return 0; }\n")
        (self.root / "src/helper.c").write_text("int helper(void) { return 1; }\n")
        (self.root / "src/image.build").write_text("[virtual=x86_64,multiboot] .boot = {}\n")
        self.pilot = Pilot(SimBackend(Workspace(self.root)))

    def call(self, tool, **arguments):
        result = self.pilot.call(tool, arguments)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["simulated"])
        self.assertEqual(result["backend"], "sim")
        return result["data"]

    def assert_tool_error(self, tool, code, **arguments):
        result = self.pilot.call(tool, arguments)
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"]["code"], code)

    def test_complete_simulated_workflow(self):
        self.assertFalse(self.call("doctor")["checks"]["guest_ssh"])
        build = self.call("build", sources=["src/probe.c", "src/helper.c"],
                          include_dirs=["src"], libraries=["slog2"], output="build/clockcycles-probe")
        self.assertEqual(build["target"], TARGET)
        self.assertEqual(build["command"], ["qcc", "-Vgcc_ntox86_64", "-o", "./build/clockcycles-probe",
                                            "-I./src", "./src/probe.c", "./src/helper.c", "-lslog2"])
        self.assertTrue((self.root / build["artifact"]).read_bytes().startswith(SIM_EXECUTABLE))

        ifs = self.call("mkifs", buildfile="src/image.build", output="build/minimal.ifs")
        self.assertTrue((self.root / ifs["artifact"]).read_bytes().startswith(SIM_IFS))
        boot = self.call("boot")
        self.assertTrue(boot["guest_ready"])
        self.assertIn("QNX Neutrino 8.0", (self.root / boot["serial_log"]).read_text())
        self.assertTrue(self.call("doctor")["checks"]["guest_ssh"])

        self.call("deploy", artifact=build["artifact"])
        args = ["sample with spaces", "$(this stays an argument)", ""]
        run = self.call("run", name="clockcycles-probe", args=args)
        self.assertEqual(run["args"], args)
        self.assertEqual(run["exit_code"], 0)
        self.assertEqual(len(self.call("slog2", lines=2)["lines"]), 2)

        first = self.call("latency", samples=31, period_us=1200)
        self.assertEqual(first, self.call("latency", samples=31, period_us=1200))
        self.assertEqual(first["period_us"], 1200)
        self.assertEqual(sum(item["count"] for item in first["histogram"]), 31)
        self.assertEqual([item["upper_us"] for item in first["histogram"]], [*BIN_UPPER_US, None])
        self.assertLessEqual(first["min_us"], first["mean_us"])
        self.assertLessEqual(first["mean_us"], first["max_us"])
        self.assertEqual([first[key] for key in ("p50_us", "p90_us", "p99_us")], [0.65, 5.2, 11.4])

        trace = self.call("trace", seconds=3)
        trace_bytes = (self.root / trace["artifact"]).read_bytes()
        self.assertEqual(trace["bytes"], len(trace_bytes))
        self.assertTrue(trace_bytes.startswith(SIM_KEV))
        self.assertEqual(self.call("trace", seconds=3), trace)
        self.assertEqual((self.root / trace["artifact"]).read_bytes(), trace_bytes)
        self.assertTrue(self.call("stop")["stopped"])
        self.assertFalse(self.call("stop")["stopped"])
        self.assert_tool_error("run", "not_booted", name="clockcycles-probe")
        self.call("boot")
        self.assert_tool_error("run", "not_deployed", name="clockcycles-probe")

    def test_boot_reuse_and_standalone_ifs(self):
        (self.root / "vm.ifs").write_bytes(SIM_IFS)
        boot = self.call("boot", ifs="vm.ifs", serial_marker=PROBE_PREFIX)
        self.assertTrue(boot["guest_ready"])
        self.assertFalse(boot["guest_ssh"])
        self.assertTrue(boot["serial_marker_seen"])
        self.assertTrue(self.call("boot", ifs="vm.ifs")["reused"])
        self.assert_tool_error("slog2", "guest_ssh_unavailable")
        self.call("build", sources=["src/probe.c"], output="build/app")
        self.assertEqual(self.call("deploy", artifact="build/app")["guest_channel"], "serial")
        self.assertEqual(self.call("run", name="app")["guest_channel"], "serial")
        self.assert_tool_error("boot", "vm_already_running")
        self.call("stop")
        self.assert_tool_error("boot", "invalid_image", image="vm.ifs")
        self.assert_tool_error("boot", "file_not_found", image="missing.qcow2")

    def test_cli_reuses_persisted_simulator_state(self):
        def cli(*args):
            return subprocess.run([sys.executable, "-m", "qnx_pilot", "--backend", "sim", "--workspace",
                                   str(self.root), *args], capture_output=True, text=True, timeout=10)

        self.assertEqual(cli("boot").returncode, 0)
        result = cli("doctor")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["data"]["checks"]["guest_ssh"])
        invalid = cli("run", "--name", "missing", "--arg=--literal")
        self.assertEqual(invalid.returncode, 1)
        self.assertEqual(json.loads(invalid.stdout)["error"]["code"], "not_deployed")

    def test_paths_are_scoped_and_outputs_preserve_inputs(self):
        self.assert_tool_error("build", "invalid_path", sources=["../outside.c"], output="build/app")
        self.assert_tool_error("build", "invalid_path", sources=["src/probe.c"], output="/tmp/app")
        self.assert_tool_error("build", "invalid_path", sources=["src/probe.c"], output="src/probe.c")
        self.assert_tool_error("mkifs", "invalid_path", buildfile="src/image.build", output="src/image.build")
        (self.root / "escape").symlink_to(self.root.parent, target_is_directory=True)
        self.assert_tool_error("build", "invalid_path", sources=["src/probe.c"], output="escape/app")
        self.assertEqual((self.root / "src/probe.c").read_text(), "int main(void) { return 0; }\n")

    def test_rejects_invalid_arguments(self):
        self.assert_tool_error("build", "invalid_arguments", sources="src/probe.c", output="build/app")
        self.assert_tool_error("run", "invalid_arguments", name="app", args=["new\nline"])
        self.assert_tool_error("trace", "invalid_arguments", seconds=True)
        self.assert_tool_error("trace", "invalid_arguments", seconds=11)
        self.assert_tool_error("doctor", "invalid_arguments", host="somewhere")
        self.assert_tool_error("build", "invalid_arguments", sources=[])
        self.assert_tool_error("other", "unknown_tool")

    def test_deploy_requires_a_simulated_compiler_artifact(self):
        self.call("boot")
        self.assert_tool_error("deploy", "invalid_artifact", artifact="src/probe.c")


class ProbeParserTests(unittest.TestCase):
    def test_parses_one_well_formed_result_among_program_output(self):
        sample = summarize(list(range(100)), 1000)
        response = "guest startup\n" + PROBE_PREFIX + json.dumps(sample) + "\n"
        self.assertEqual([sample[field] for field in ("p50_us", "p90_us", "p99_us")], [49, 89, 98])
        self.assertEqual(parse_probe(response, 100, 1000), sample)

    def test_rejects_non_finite_and_inconsistent_results(self):
        sample = summarize([0.25, 0.5], 1000)
        for changed in ({"mean_us": float("nan")}, {"samples": 3}, {"histogram": []}, {"p99_us": 100.0}):
            with self.subTest(changed=changed), self.assertRaisesRegex(PilotError, "Probe"):
                parse_probe(PROBE_PREFIX + json.dumps({**sample, **changed}), 2, 1000)
