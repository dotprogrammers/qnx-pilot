import json
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qnx_pilot.core import Pilot, TOOLS, Workspace
from qnx_pilot.sim import SimBackend
from qnx_pilot.ssh import SshBackend, SshConfig


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.workspace = Workspace(self.root)

    def receipt(self, outcome):
        return json.loads((self.root / outcome["evidence"]).read_text())

    def test_sim_records_success_failure_and_serial_snapshot(self):
        pilot = Pilot(SimBackend(self.workspace))
        failed = pilot.call("run", {"name": "missing"})
        first = pilot.call("boot", {})
        second = pilot.call("boot", {})
        self.assertEqual(len({r["evidence"] for r in (failed, first, second)}), 3)
        self.assertFalse(self.receipt(failed)["result"]["ok"])
        event = self.receipt(first)
        self.assertEqual(event["mode"], "simulated")
        self.assertEqual(event["commands"], [])
        self.assertIn("QNX Neutrino 8.0", (self.root / event["serial_snapshot"]).read_text())

    def test_every_ssh_tool_plans_the_same_transport_without_connecting(self):
        (self.root / "x.c").write_text("int main(void) { return 0; }\n")
        (self.root / "x.build").write_text("# fixture\n")
        arguments = {
            "build": {"sources": ["x.c"], "output": "build/x"},
            "mkifs": {"buildfile": "x.build", "output": "build/x.ifs"},
            "boot": {"ifs": "build/x.ifs", "serial_marker": "DEMO READY"},
            "deploy": {"artifact": "build/x"},
            "run": {"name": "x", "args": ["a b", "single'quote"]},
        }
        backend = SshBackend(self.workspace, SshConfig(container="qnx-pilot-toolchain"), dry_run=True)
        with patch("qnx_pilot.ssh.subprocess.run") as spawn:
            for name in TOOLS:
                with self.subTest(name=name):
                    result = Pilot(backend).call(name, arguments.get(name, {}))
                    self.assertTrue(result["ok"], result)
                    self.assertTrue(result["dry_run"])
                    commands = result["data"]["planned_ssh"]
                    self.assertTrue(commands)
                    self.assertEqual(self.receipt(result)["commands"], commands)
                    for command in commands:
                        self.assertEqual(shlex.split(command["shell"]), command["argv"])
                        self.assertNotIn("exit_code", command)
            spawn.assert_not_called()
        self.assertFalse((self.root / "build").exists())

    def test_receipt_records_invoked_argv_and_observed_version(self):
        backend = SshBackend(self.workspace, SshConfig())

        def fake_ssh(argv, **kwargs):
            kwargs["stdout"].write(b"idle\n")
            kwargs["stderr"].write(b"QNX_PILOT_VERSION qemu QEMU emulator version 9.2\n")
            return subprocess.CompletedProcess(argv, 0)

        with patch("qnx_pilot.ssh.subprocess.run", side_effect=fake_ssh) as spawn:
            result = Pilot(backend).call("stop", {})
        (command,) = self.receipt(result)["commands"]
        self.assertEqual(command["argv"], spawn.call_args.args[0])
        self.assertEqual(command["exit_code"], 0)
        self.assertEqual(command["observed_versions"]["qemu"], ["QEMU emulator version 9.2"])
        preview = Pilot(SshBackend(self.workspace, backend.config, dry_run=True)).call("stop", {})
        self.assertEqual(command["argv"], preview["data"]["planned_ssh"][0]["argv"])
