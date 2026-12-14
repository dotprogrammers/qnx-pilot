"""A deterministic, file-backed QNX development workflow for offline use."""

import fcntl
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .core import (
    ASSETS, DEFAULT_DISK, TARGET, PilotError, Workspace, atomic_write, boot_disk,
    build_command, json_bytes, program_name, relative_path,
)
from .latency import PROBE_PREFIX, summarize


SIM_EXECUTABLE = b"QNX Pilot simulated QNX 8.0 x86_64 executable\n"
SIM_IFS = b"QNX Pilot simulated QNX 8.0 x86_64 IFS\n"
SIM_KEV = b"QNX Pilot simulated QNX 8.0 kernel event trace\n"


def fixture(name: str) -> str:
    return (ASSETS / "fixtures" / name).read_text(encoding="utf-8")


def simulated_latency(samples: int, period_us: int) -> dict[str, Any]:
    seed = json.loads(fixture("jitter-offsets.json"))
    return summarize([seed[index % len(seed)] for index in range(samples)], period_us)


class SimBackend:
    name = "sim"

    def __init__(self, workspace: Workspace):
        self.workspace = workspace
        self.state_dir = workspace.root / ".qnx-pilot" / "sim"
        if not self.state_dir.resolve().is_relative_to(workspace.root):
            raise PilotError("invalid_path", "Simulator state directory leaves the workspace.")
        self.vm_file = self.state_dir / "vm.json"
        self.serial_log = self.state_dir / "serial.log"

    @contextmanager
    def locked(self) -> Iterator[None]:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with (self.state_dir / "lock").open("ab") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def vm(self) -> dict[str, Any] | None:
        try:
            return json.loads(self.vm_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (ValueError, UnicodeError) as exc:
            raise PilotError("invalid_sim_state", "Simulator state is unreadable. Run stop to reset it.") from exc

    def require_vm(self, *, ssh: bool = False) -> dict[str, Any]:
        vm = self.vm()
        if vm is None:
            raise PilotError("not_booted", "Start a simulated QNX VM with boot first.")
        if ssh and self.channel(vm) != "ssh":
            raise PilotError("guest_ssh_unavailable", "This tool requires the simulated guest SSH service.")
        return vm

    def channel(self, vm: dict[str, Any]) -> str:
        identity = vm["identity"]
        return "ssh" if identity.get("guest_ssh", identity["image"] is not None) else "serial"

    def require_program(self, name: str) -> str:
        program_name(name)
        with self.locked():
            vm = self.require_vm()
            if name not in vm["programs"]:
                raise PilotError("not_deployed", f"Deploy {name} to the VM first.")
            return self.channel(vm)

    def doctor(self) -> dict[str, Any]:
        checks = dict.fromkeys(("sdp_env", "qcc", "qcc_x86_64", "mkifs", "qemu"), True)
        with self.locked():
            vm = self.vm()
            checks["guest_ssh"] = vm is not None and self.channel(vm) == "ssh"
        return {"target": TARGET, "qnx_version": "8.0", "ready": True, "checks": checks}

    def build(self, sources: list[str], output: str, include_dirs: list[str], libraries: list[str]) -> dict[str, Any]:
        command = build_command(sources, f"./{relative_path(output)}", include_dirs, libraries)
        destination = self.workspace.output(output)
        digests = {}
        for source in sources:
            source_path = self.workspace.file(source)
            if source_path.resolve() == destination.resolve():
                raise PilotError("invalid_path", "Build output would overwrite a source file.")
            digests[source] = hashlib.sha256(source_path.read_bytes()).hexdigest()
        for include_dir in include_dirs:
            self.workspace.directory(include_dir)
        atomic_write(destination, SIM_EXECUTABLE + json_bytes({"command": command, "sources": digests}))
        return {"target": TARGET, "artifact": output, "location": "workspace", "command": command,
                "stdout": fixture("qcc.txt").format(output=output).strip()}

    def mkifs(self, buildfile: str, output: str) -> dict[str, Any]:
        source = self.workspace.file(buildfile)
        destination = self.workspace.output(output)
        if source.resolve() == destination.resolve():
            raise PilotError("invalid_path", "IFS output would overwrite the buildfile.")
        command = ["mkifs", "-v", f"./{buildfile}", f"./{output}"]
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        atomic_write(destination, SIM_IFS + json_bytes({"buildfile": buildfile, "sha256": digest}))
        return {"target": TARGET, "artifact": output, "location": "workspace", "command": command,
                "stdout": fixture("mkifs.txt").format(output=output).strip()}

    def boot(
        self, image_format: str, nic: str, wait: int, image: str | None = None, ifs: str | None = None,
        serial_marker: str | None = None, guest_ssh: str = "auto",
    ) -> dict[str, Any]:
        image = boot_disk(image, ifs)
        if image is not None and (image != DEFAULT_DISK or self.workspace.path(image).exists()):
            self.workspace.file(image)
        if ifs is not None:
            self.workspace.file(ifs)
        ssh = guest_ssh == "on" or (guest_ssh == "auto" and image is not None)
        identity = {"image": image, "image_format": image_format, "ifs": ifs, "nic": nic, "guest_ssh": ssh}
        with self.locked():
            vm = self.vm()
            if vm is not None:
                vm["identity"].setdefault("guest_ssh", vm["identity"]["image"] is not None)
            if vm is not None and vm["identity"] != identity:
                raise PilotError("vm_already_running", "Stop the current VM before booting a different image.")
            if vm is None:
                console = fixture("qemu-serial.txt")
                if image is None:
                    console = console.replace("[sim] slogger2 and guest sshd ready", "[sim] QNX Pilot 8.0 x86_64 serial IFS")
                    console += PROBE_PREFIX + json_bytes(simulated_latency(100, 1000)).decode()
                console += "[sim] QNX_PILOT_CONSOLE_READY\n"
                atomic_write(self.serial_log, console.encode())
                atomic_write(self.vm_file, json_bytes({"identity": identity, "programs": []}))
            serial_tail = self.serial_log.read_text(encoding="utf-8").strip()
        return {**identity, "location": "workspace", "guest_ready": True, "serial_ready": True, "reused": vm is not None,
                "serial_log": str(self.serial_log.relative_to(self.workspace.root)), "serial_tail": serial_tail,
                "serial_marker_seen": serial_marker in serial_tail if serial_marker is not None else None}

    def deploy(self, artifact: str, name: str | None = None) -> dict[str, Any]:
        path = self.workspace.file(artifact)
        name = program_name(name if name is not None else path.name)
        with path.open("rb") as handle:
            if handle.read(len(SIM_EXECUTABLE)) != SIM_EXECUTABLE:
                raise PilotError("invalid_artifact", "Deploy an executable produced by the sim build tool.")
        with self.locked():
            vm = self.require_vm()
            if name not in vm["programs"]:
                vm["programs"].append(name)
                atomic_write(self.vm_file, json_bytes(vm))
        return {"artifact": artifact, "name": name, "guest_path": f"/tmp/qnx-pilot/{name}",
                "guest_channel": self.channel(vm)}

    def run(self, name: str, args: list[str], timeout: int) -> dict[str, Any]:
        channel = self.require_program(name)
        return {"name": name, "args": args, "exit_code": 0, "guest_channel": channel,
                "stdout": fixture("run.txt").format(name=name).strip(), "stderr": ""}

    def slog2(self, lines: int) -> dict[str, Any]:
        with self.locked():
            self.require_vm(ssh=True)
        return {"lines": fixture("slog2.txt").splitlines()[-lines:]}

    def latency(self, name: str, samples: int, period_us: int, timeout: int) -> dict[str, Any]:
        channel = self.require_program(name)
        return {"probe": name, "guest_channel": channel, **simulated_latency(samples, period_us)}

    def trace(self, seconds: int, output: str) -> dict[str, Any]:
        with self.locked():
            self.require_vm(ssh=True)
        destination = self.workspace.output(output)
        events = json.loads(fixture("trace-events.json"))
        data = SIM_KEV + json_bytes({"duration_seconds": seconds, "events": events})
        atomic_write(destination, data)
        return {"artifact": output, "location": "workspace", "duration_seconds": seconds, "bytes": len(data)}

    def stop(self) -> dict[str, Any]:
        with self.locked():
            running = self.vm_file.exists()
            self.vm_file.unlink(missing_ok=True)
        return {"stopped": running}
