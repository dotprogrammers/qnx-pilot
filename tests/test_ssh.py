import io
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qnx_pilot.core import Pilot, PilotError, Workspace
from qnx_pilot.ssh import CommandResult, SshBackend, SshConfig


class SshBackendTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.backend = SshBackend(Workspace(self.root), SshConfig())

    def test_ssh_connect_error_and_missing_sdp_are_distinct(self):
        pilot = Pilot(self.backend)
        with patch.object(self.backend, "remote", side_effect=PilotError("ssh_unavailable", "Host unreachable")):
            disconnected = pilot.call("doctor", {})
        self.assertEqual(disconnected["error"]["code"], "ssh_unavailable")
        self.assertFalse(disconnected["error"]["checks"]["ssh"])
        with patch.object(self.backend, "remote", side_effect=[CommandResult(0, "qemu=yes", ""),
                                                              CommandResult(76, "", "connection refused")]):
            incomplete = pilot.call("doctor", {})
        self.assertFalse(incomplete["simulated"])
        self.assertEqual(incomplete["error"]["code"], "toolchain_unavailable")
        self.assertIn("/opt/qnx/qnx800/qnxsdp-env.sh", incomplete["error"]["message"])
        self.assertTrue(incomplete["error"]["checks"]["qemu"])
        self.assertFalse(incomplete["error"]["checks"]["qcc_x86_64"])

    def test_build_sends_only_sources_and_project_headers(self):
        (self.root / "src").mkdir()
        (self.root / "include").mkdir()
        (self.root / "src/app.c").write_text("/* source */")
        (self.root / "src/local.h").write_text("/* source header */")
        (self.root / "include/more.h").write_text("/* include header */")
        (self.root / "src/private.txt").write_text("This file is outside the build input set.")
        with patch.object(self.backend, "remote", return_value=CommandResult(0, "", "")) as remote:
            build = self.backend.build(["src/app.c"], "build/app", ["include"], ["slog2"])
        call = remote.call_args
        script = call.args[0]
        subprocess.run(["bash", "-n"], input=script, text=True, check=True)
        self.assertIn("qcc -Vgcc_ntox86_64 -o", script)
        self.assertIn("-I./include ./src/app.c -lslog2", script)
        self.assertTrue(call.kwargs["toolchain"])
        with tarfile.open(fileobj=io.BytesIO(call.kwargs["payload"])) as bundle:
            self.assertEqual(bundle.getnames(), ["include/more.h", "src/app.c", "src/local.h"])
        self.assertEqual(build["location"], "build_host")

    def test_boot_uses_separate_disk_and_multiboot_ifs(self):
        replies = [CommandResult(0, "started", ""), CommandResult(0, "QNX 8.0.0", ""),
                   CommandResult(0, "QNX serial output", "")]
        with patch.object(self.backend, "remote", side_effect=replies) as remote:
            boot = self.backend.boot("vmdk", "virtio", 10, "images/qnx.vmdk", "images/ifs.bin")
        for call in remote.call_args_list:
            subprocess.run(["bash", "-n"], input=call.args[0], text=True, check=True)
        launch = remote.call_args_list[0].args[0]
        self.assertIn('file=$root/images/qnx.vmdk,format=vmdk,if=ide', launch)
        self.assertIn('-kernel "$root/images/ifs.bin"', launch)
        self.assertIn("hostfwd=tcp:127.0.0.1:2222-:22", launch)
        self.assertIn("-serial chardev:pilotserial", launch)
        self.assertIn('-display none', launch)
        self.assertTrue(boot["guest_ready"])
        self.assertEqual(boot["serial_tail"], "QNX serial output")

    def test_boot_can_forward_guest_ssh_with_only_an_ifs(self):
        replies = [CommandResult(0, "started", ""), CommandResult(76, "", "Connection refused"),
                   CommandResult(0, "console=yes\nseen\nQNX_PILOT_CONSOLE_READY", "")]
        with patch.object(self.backend, "remote", side_effect=replies) as remote:
            result = self.backend.boot("qcow2", "virtio", 10, ifs="build/custom.ifs",
                                       guest_ssh="on", serial_marker="QNX_PILOT_CONSOLE_READY")
        launch = remote.call_args_list[0].args[0]
        self.assertNotIn("-drive", launch)
        self.assertIn("hostfwd=tcp:127.0.0.1:2222-:22", launch)
        self.assertTrue(result["serial_ready"])
        self.assertTrue(result["guest_ready"])
        self.assertFalse(result["guest_ssh"])

    def test_guest_nonzero_status_is_a_program_error(self):
        with patch.object(self.backend, "guest", return_value=CommandResult(0, "work output", "error\nQNX_PILOT_EXIT=66")):
            result = Pilot(self.backend).call("run", {"name": "app"})
        self.assertEqual(result["error"]["code"], "guest_program_failed")
        self.assertEqual(result["error"]["exit_code"], 66)
        self.assertEqual(result["error"]["stderr"], "error")

    def test_guest_arguments_are_shell_quoted_after_remote_routing(self):
        argument = '"; $(touch marker); #'
        with patch.object(self.backend, "remote", return_value=CommandResult(0, "output", "\nQNX_PILOT_EXIT=0")) as remote:
            result = self.backend.run("app", [argument], 10)
        self.assertEqual(result["args"], [argument])
        script = remote.call_args.args[0]
        subprocess.run(["bash", "-n"], input=script, text=True, check=True)
        self.assertIn("root@127.0.0.1", script)
        self.assertIn("uname -s", script)
        self.assertIn("timeout -k 2s 10s", script)
        self.assertIn("touch marker", script)

    def test_trace_passes_bounded_capture_to_the_qnx_guest(self):
        with patch.object(self.backend, "remote", return_value=CommandResult(0, "2048", "")) as remote:
            result = self.backend.trace(2, "build/qnx.kev")
        script = remote.call_args.args[0]
        subprocess.run(["bash", "-n"], input=script, text=True, check=True)
        self.assertIn("tracelogger -n0 -s 2 -S 8M", script)
        self.assertEqual(result["bytes"], 2048)
        self.assertEqual(result["location"], "build_host")

    def test_default_uses_a_portable_alias_and_accepts_explicit_host(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(SshConfig.from_environment().host, "qnx-build")
            os.environ["QNX_PILOT_HOST"] = "builder@lab.example"
            self.assertEqual(SshConfig.from_environment().host, "builder@lab.example")

    def test_config_rejects_ssh_option_injection(self):
        with patch.dict(os.environ, {"QNX_PILOT_HOST": "-oProxyCommand=other"}, clear=True):
            with self.assertRaisesRegex(PilotError, "hostname"):
                SshConfig.from_environment()
