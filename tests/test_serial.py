import re
import socket
import subprocess
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from qnx_pilot.core import Pilot, PilotError, Workspace
from qnx_pilot.serial_console import Console, operate
from qnx_pilot.ssh import CommandResult, SshBackend, SshConfig


class SerialTests(unittest.TestCase):
    def test_chunk_transfer_round_trips_binary_bytes(self):
        payload = bytes(range(256)) * 30 + b"\x00"
        with TemporaryDirectory() as directory:
            console = Console(None)

            def execute(command, deadline):
                subprocess.run(["sh", "-c", command], cwd=directory, check=True)
                return ""

            with patch.object(console, "require", side_effect=execute):
                console.upload(payload, "app", time.monotonic() + 4)
            self.assertEqual((Path(directory) / "app").read_bytes(), payload)

    def test_corrupt_transfer_never_replaces_a_deployed_program(self):
        with patch("sys.stderr"), patch("qnx_pilot.serial_console.socket.socket"), patch.object(Console, "upload"), \
                patch.object(Console, "command", return_value=(0, "")), \
                patch.object(Console, "require", side_effect=["QNX\n8.0.0", "", "bad digest"]) as require:
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                operate("guest.sock", "deploy", "app", [], 10, b"binary")
            self.assertIn("sha1sum", require.call_args.args[0])
            self.assertFalse(any("mv -f" in call.args[0] for call in require.call_args_list))

    def test_frames_output_and_status_even_with_command_echo(self):
        client, guest = socket.socketpair()

        def respond():
            line = guest.makefile("rb").readline()
            token = re.search(rb"S%s\\n' ([0-9a-f]+);", line).group(1)
            guest.sendall(line + b"\r\nS" + token + b"\r\napp output")
            guest.sendall(b"\r\nE" + token + b":7\r\n# ")

        with client, guest, ThreadPoolExecutor() as pool:
            guest.settimeout(3)
            reply = pool.submit(respond)
            self.assertEqual(Console(client).command("program 'two words'", time.monotonic() + 4), (7, "app output"))
            reply.result()

    def test_falls_back_on_preflight_failure_without_replaying_failed_ssh_run(self):
        with TemporaryDirectory() as directory:
            backend = SshBackend(Workspace(Path(directory)), SshConfig())
            unavailable = PilotError("guest_ssh_unavailable", "port closed")
            with patch.object(backend, "guest", side_effect=unavailable), patch.object(backend, "serial_action") as serial:
                serial.return_value = {"exit_code": 0, "stdout": "from serial", "stderr": ""}
                pilot = Pilot(backend)
                deploy = pilot.call("deploy", {"artifact": "build/app"})
                run = pilot.call("run", {"name": "app", "args": ["two words"]})
                self.assertEqual(deploy["data"]["guest_channel"], "serial")
                self.assertEqual(run["data"]["stdout"], "from serial")
                self.assertEqual(serial.call_args_list[0].args, ("deploy", "app", [], 180, "build/app"))
                self.assertEqual(serial.call_args_list[1].args, ("run", "app", ["two words"], 20))
            with patch.object(backend, "guest", side_effect=[CommandResult(0, "", ""), unavailable]):
                with patch.object(backend, "serial_action") as serial:
                    outcome = Pilot(backend).call("run", {"name": "app"})
                self.assertEqual(outcome["error"]["code"], "guest_ssh_unavailable")
                serial.assert_not_called()
