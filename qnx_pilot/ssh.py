"""Drive the QNX SDP and a headless QEMU guest over the build host's SSH connection."""

import hashlib
import io
import json
import os
import re
import shlex
import subprocess
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .core import QCC_VARIANT, TARGET, PilotError, Workspace, boot_disk, build_command, program_name, relative_path
from .evidence import active
from .latency import parse_probe


GUEST_DIR = "/tmp/qnx-pilot"
VM_DIR = ".qnx-pilot/vm"
SERIAL_LOG = f"{VM_DIR}/serial.log"
SERIAL_SOCKET = f"{VM_DIR}/serial.sock"
CONSOLE_MARKER = "QNX_PILOT_CONSOLE_READY"
MAX_INPUT_BYTES = 16 * 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024
SSH_OPTIONS = ["-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=4"]

HOST_RECEIPT = r"""
pilot_exec() {
    printf '\nQNX_PILOT_COMMAND' >&2
    printf ' %q' "$@" >&2
    printf '\n' >&2
    "$@"
}
pilot_version() {
    tool=$1
    shift
    version=$(timeout 4s "$@" 2>&1) || return 0
    while IFS= read -r line; do printf 'QNX_PILOT_VERSION %s %s\n' "$tool" "$line" >&2; done <<< "$version"
}
"""

SDP_VERSIONS = f"""
if command -v qcc >/dev/null; then pilot_version qcc qcc -V{QCC_VARIANT} --version; fi
if command -v mkifs >/dev/null; then
    if command -v use >/dev/null; then pilot_version mkifs use -i "$(command -v mkifs)"; fi
    pilot_version mkifs_sha256 sha256sum -- "$(command -v mkifs)"
fi
"""

VM_STATE = f"""
vm_dir="$root/{VM_DIR}"
inside_workspace "$vm_dir"
mkdir -p -- "$vm_dir"
exec 9>"$vm_dir/lock"
flock -w 10 9 || {{ echo 'Another QNX Pilot VM operation is in progress.' >&2; exit 75; }}
vm_running() {{
    test -s "$vm_dir/qemu.pid" || return 1
    read -r pid < "$vm_dir/qemu.pid"
    [[ "$pid" =~ ^[1-9][0-9]*$ ]] && kill -0 "$pid" 2>/dev/null &&
        grep -zFxq -- "$vm_dir/qemu.pid" "/proc/$pid/cmdline" 2>/dev/null
}}
"""

ON_QNX = r"""guest_version="$(uname -s) $(uname -r)"
printf 'QNX_PILOT_VERSION guest %s\n' "$guest_version" >&2
case "$guest_version" in
    'QNX 8.0'|'QNX 8.0.'*) ;;
    *) echo 'The forwarded SSH service is not a QNX 8.0 guest.' >&2; exit 78 ;;
esac
"""


@dataclass(frozen=True)
class SshConfig:
    host: str = "qnx-build"
    root: str = "/root/qnx-pilot"
    sdp_env: str = "/opt/qnx/qnx800/qnxsdp-env.sh"
    container: str = ""
    container_root: str = "/work"
    guest_user: str = "root"
    guest_port: int = 2222

    @classmethod
    def from_environment(cls) -> "SshConfig":
        container = os.getenv("QNX_PILOT_CONTAINER", cls.container)
        container_root = os.getenv("QNX_PILOT_CONTAINER_ROOT", cls.container_root)
        try:
            config = cls(
                host=os.getenv("QNX_PILOT_HOST", cls.host),
                root=os.getenv("QNX_PILOT_REMOTE_ROOT", cls.root),
                sdp_env=os.getenv("QNX_PILOT_SDP_ENV", f"{container_root}/infra/qnx-env.sh" if container else cls.sdp_env),
                container=container,
                container_root=container_root,
                guest_user=os.getenv("QNX_PILOT_GUEST_USER", cls.guest_user),
                guest_port=int(os.getenv("QNX_PILOT_GUEST_PORT", str(cls.guest_port))),
            )
        except ValueError as exc:
            raise PilotError("invalid_config", "QNX_PILOT_GUEST_PORT must be an integer.") from exc
        if not re.fullmatch(r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*@)?[A-Za-z0-9][A-Za-z0-9.-]*", config.host):
            raise PilotError("invalid_config", "QNX_PILOT_HOST must be a hostname or user@hostname.")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", config.guest_user) or not 1 <= config.guest_port <= 65535:
            raise PilotError("invalid_config", "Invalid guest SSH user or port.")
        if config.container and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", config.container):
            raise PilotError("invalid_config", "QNX_PILOT_CONTAINER must be a Docker container name.")
        for path in (config.root, config.sdp_env, config.container_root):
            if not path.startswith("/"):
                raise PilotError("invalid_config", f"Expected an absolute host path: {path!r}")
            try:
                relative_path(path[1:])
            except PilotError as exc:
                raise PilotError("invalid_config", f"Invalid absolute host path: {path!r}") from exc
        return config


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


def tail_output(handle: Any) -> str:
    size = handle.seek(0, os.SEEK_END)
    handle.seek(max(0, size - MAX_OUTPUT_BYTES))
    text = handle.read().decode("utf-8", errors="replace").rstrip("\n")
    if size > MAX_OUTPUT_BYTES:
        return "[output truncated]\n" + text
    return text


class SshBackend:
    name = "ssh"

    def __init__(self, workspace: Workspace, config: SshConfig, *, dry_run: bool = False):
        self.workspace = workspace
        self.config = config
        self.dry_run = dry_run

    def remote(
        self, script: str, *, payload: bytes = b"", timeout: int = 20,
        toolchain: bool = False, check: bool = True,
    ) -> CommandResult:
        command = shlex.join(["bash", "-c", "set -e\n" + HOST_RECEIPT + script])
        if toolchain and self.config.container:
            name = shlex.quote(self.config.container)
            command = (
                f"test \"$(docker inspect -f '{{{{.State.Running}}}}' {name} 2>/dev/null)\" = true "
                "|| { echo 'QNX toolchain container is not running. See docs/toolchain.md.' >&2; exit 72; }; "
                f"exec docker exec -i {name} {command}"
            )
        argv = ["ssh", *SSH_OPTIONS, "--", self.config.host, command]
        event = {"argv": argv, "shell": shlex.join(argv), "timeout_seconds": timeout,
                 "stdin_bytes": len(payload)}
        if payload:
            event["stdin_sha256"] = hashlib.sha256(payload).hexdigest()
        receipt = active.get()
        if receipt is not None:
            receipt.commands.append(event)
        if self.dry_run:
            return CommandResult(0, "", "")
        try:
            with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
                proc = subprocess.run(
                    argv,
                    input=payload, stdout=stdout, stderr=stderr, timeout=timeout, check=False,
                )
                commands, versions, messages = [], {}, []
                for line in tail_output(stderr).split("\n"):
                    if line.startswith("QNX_PILOT_COMMAND "):
                        commands.append(line.removeprefix("QNX_PILOT_COMMAND "))
                    elif line.startswith("QNX_PILOT_VERSION "):
                        tool, _, version = line.removeprefix("QNX_PILOT_VERSION ").partition(" ")
                        versions.setdefault(tool, []).append(version)
                    else:
                        messages.append(line)
                result = CommandResult(proc.returncode, tail_output(stdout), "\n".join(messages).strip("\n"))
                event.update(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr,
                             observed_commands=commands, observed_versions=versions)
        except FileNotFoundError as exc:
            event["transport_error"] = str(exc)
            raise PilotError("ssh_unavailable", "OpenSSH client executable ssh is required for the ssh backend.") from exc
        except subprocess.TimeoutExpired as exc:
            event["transport_error"] = f"Timed out after {timeout} seconds"
            raise PilotError("timed_out", f"Build host SSH command timed out after {timeout} seconds.") from exc
        if check and result.returncode:
            raise self.command_error(result)
        return result

    def command_error(self, result: CommandResult) -> PilotError:
        errors = {
            65: ("invalid_path", "Path leaves the build-host workspace."),
            66: ("file_not_found", "Required build-host file was not found."),
            72: ("toolchain_unavailable", "The build host toolchain or QEMU is unavailable."),
            73: ("vm_already_running", "Stop the current VM before booting a different image."),
            75: ("vm_busy", "Another VM lifecycle operation is in progress."),
            76: ("guest_ssh_unavailable", "Cannot SSH to the QNX guest. Boot it and check guest key authentication."),
            78: ("guest_requirements", "The QNX guest is missing a required program or configuration."),
            79: ("serial_unavailable", "The managed VM did not provide a usable QNX 8.0 serial shell."),
            124: ("timed_out", "The build-host or QNX guest command exceeded its time limit."),
            255: ("ssh_unavailable", f"Cannot SSH to {self.config.host}. Check the host key and key authentication."),
        }
        code, message = errors.get(result.returncode, ("command_failed", "The QNX operation failed."))
        return PilotError(code, message, exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)

    def host_workspace(self, *, toolchain: bool = True) -> str:
        directory = self.config.container_root if self.config.container and toolchain else self.config.root
        return f"""
root={shlex.quote(directory)}
mkdir -p -- "$root"
root=$(realpath -- "$root")
cd -- "$root"
inside_workspace() {{
    case "$(realpath -m -- "$1")" in "$root/"*) ;;
        *) echo 'Path leaves the build-host workspace.' >&2; exit 65 ;;
    esac
}}
"""

    def require_sdp(self, binary: str) -> str:
        path = shlex.quote(self.config.sdp_env)
        return f"""
if ! test -r {path} || ! . {path} >&2 || ! command -v {binary} >/dev/null; then
    echo 'QNX SDP 8.0 is unavailable. Check QNX_PILOT_SDP_ENV and see docs/toolchain.md.' >&2
    exit 72
fi
{SDP_VERSIONS}
"""

    def guest_command(self, script: str, timeout: int) -> str:
        prefix = ""
        namespace = ""
        if self.config.container:
            name = shlex.quote(self.config.container)
            namespace = f"""
namespace_pid=$(docker inspect -f '{{{{.State.Pid}}}}' {name} 2>/dev/null) || exit 76
[[ "$namespace_pid" =~ ^[0-9]+$ ]] && (( namespace_pid > 1 )) || exit 76
"""
            prefix = 'nsenter --net="/proc/$namespace_pid/ns/net" -- '
        guest_shell = shlex.join(["sh", "-c", "set -e\n" + ON_QNX + script])
        args = [
            "ssh", *SSH_OPTIONS, "-p", str(self.config.guest_port), "--",
            f"{self.config.guest_user}@127.0.0.1", guest_shell,
        ]
        # A subshell keeps failure and the redirected input local to this guest command.
        return f"""(
{namespace}
status=0
pilot_exec timeout --kill-after=2s {timeout}s {prefix}{shlex.join(args)} || status=$?
if test "$status" = 255; then exit 76; fi
exit "$status"
)"""

    def guest(self, script: str, timeout: int) -> CommandResult:
        return self.remote(self.guest_command(script, timeout), timeout=timeout + 10)

    def doctor(self) -> dict[str, Any]:
        path = shlex.quote(self.config.sdp_env)
        command = f"""
if test -r {path} && . {path} >&2; then
    echo sdp_env=yes
    if command -v qcc >/dev/null; then
        echo qcc=yes
        variants=$(qcc -V 2>&1) || true
        if grep -qw {QCC_VARIANT} <<< "$variants"; then echo qcc_x86_64=yes; fi
    fi
    if command -v mkifs >/dev/null; then echo mkifs=yes; fi
    {SDP_VERSIONS}
fi
if command -v qemu-system-x86_64 >/dev/null; then
    echo qemu=yes
    pilot_version qemu qemu-system-x86_64 --version
fi
"""
        try:
            result = self.remote(command, toolchain=True)
        except PilotError as exc:
            exc.details["checks"] = {"ssh": exc.code != "ssh_unavailable", "ready": False}
            raise
        checks = {name: f"{name}=yes" in result.stdout.splitlines()
                  for name in ("sdp_env", "qcc", "qcc_x86_64", "mkifs", "qemu")}
        checks["ssh"] = True
        ready = all(checks.values())
        guest = self.remote(self.guest_command("uname -s -r", 4), check=False)
        if self.dry_run:
            return {}
        checks["guest_ssh"] = guest.returncode == 0
        if not ready:
            raise PilotError(
                "toolchain_unavailable",
                f"QNX SDP 8.0 or QEMU is missing. Expected SDP setup script: {self.config.sdp_env}. See docs/toolchain.md.",
                ready=False, checks=checks, stderr=result.stderr,
            )
        return {"target": TARGET, "qnx_version": "8.0", "ready": True, "checks": checks, "guest": guest.stdout}

    def archive(self, files: set[str]) -> bytes:
        if len(files) > 256:
            raise PilotError("input_too_large", "A tool request can transfer at most 256 input files.")
        buffer = io.BytesIO()
        remaining = MAX_INPUT_BYTES
        with tarfile.open(fileobj=buffer, mode="w") as tar:
            for name in sorted(files):
                with self.workspace.file(name).open("rb") as source:
                    data = source.read(remaining + 1)
                remaining -= len(data)
                if remaining < 0:
                    raise PilotError("input_too_large", "A tool request can transfer at most 16 MiB of inputs.")
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o600
                tar.addfile(info, io.BytesIO(data))
        return buffer.getvalue()

    def prepare_output(self, path: str) -> str:
        return f"""
output=./{shlex.quote(relative_path(path))}
inside_workspace "$output"
mkdir -p -- "$(dirname -- "$output")"
outtmp=$(mktemp -- "$root/$(dirname -- "$output")/.pilot.XXXXXXXX")
"""

    def staged_command(self, binary: str, files: set[str], output: str, command: str) -> CommandResult:
        if output in files:
            raise PilotError("invalid_path", "Output would overwrite a workspace input.")
        return self.remote(
            self.require_sdp(binary) + self.host_workspace() + f"""
inside_workspace .qnx-pilot
mkdir -p -- .qnx-pilot
staging=$(mktemp -d -- "$root/.qnx-pilot/input.XXXXXXXX")
outtmp=
trap 'rm -rf -- "$staging"; if test -n "$outtmp"; then rm -f -- "$outtmp"; fi' EXIT
{self.prepare_output(output)}
tar --extract --file=- --directory="$staging" --no-same-owner --no-same-permissions
{command}
test -s "$outtmp"
mv -fT -- "$outtmp" "$output"
""",
            payload=self.archive(files), timeout=85, toolchain=True,
        )

    def build(self, sources: list[str], output: str, include_dirs: list[str], libraries: list[str]) -> dict[str, Any]:
        command = build_command(sources, f"./{relative_path(output)}", include_dirs, libraries)
        files = set(sources)
        header_suffixes = {".h", ".hh", ".hpp", ".inc"}
        for source in sources:
            parent = self.workspace.file(source).parent
            files.update(path.relative_to(self.workspace.root).as_posix() for path in parent.iterdir()
                         if path.suffix in header_suffixes and path.is_file())
        for directory in include_dirs:
            files.update(path.relative_to(self.workspace.root).as_posix()
                         for path in self.workspace.directory(directory).rglob("*")
                         if path.suffix in header_suffixes and path.is_file())
        result = self.staged_command(
            "qcc", files, output,
            f'(cd -- "$staging" && pilot_exec timeout 70s {shlex.join(command[:3])} "$outtmp" {shlex.join(command[4:])})\n'
            'chmod u+x "$outtmp"',
        )
        return {"target": TARGET, "artifact": output, "location": "build_host", "command": command,
                "stdout": result.stdout, "stderr": result.stderr}

    def mkifs(self, buildfile: str, output: str) -> dict[str, Any]:
        buildfile = relative_path(buildfile)
        result = self.staged_command(
            "mkifs", {buildfile}, output, f'pilot_exec timeout 70s mkifs -v "$staging/{buildfile}" "$outtmp"',
        )
        return {"target": TARGET, "artifact": output, "location": "build_host",
                "command": ["mkifs", "-v", f"./{buildfile}", f"./{output}"],
                "stdout": result.stdout, "stderr": result.stderr}

    def boot(
        self, image_format: str, nic: str, wait: int, image: str | None = None, ifs: str | None = None,
        serial_marker: str | None = None, guest_ssh: str = "auto",
    ) -> dict[str, Any]:
        image = boot_disk(image, ifs)
        kernel = ""
        require_kernel = ""
        if ifs is not None:
            ifs = relative_path(ifs)
            kernel = f'-kernel "$root/{ifs}"'
            require_kernel = f"inside_workspace ./{ifs}\ntest -f ./{ifs} || {{ echo 'Multiboot IFS missing: {ifs}' >&2; exit 66; }}"
        disk = ""
        require_disk = ""
        nic_options = "none"
        ssh_forward = guest_ssh == "on" or (guest_ssh == "auto" and image is not None)
        if image is not None:
            disk = f'-drive "file=$root/{image},format={image_format},if=ide"'
            require_disk = f"inside_workspace ./{image}\ntest -f ./{image} || {{ echo 'QNX 8.0 disk image missing: {image}' >&2; exit 66; }}"
        if image is not None or ssh_forward:
            nic_options = f"user,model={nic}"
        if ssh_forward:
            nic_options += f",hostfwd=tcp:127.0.0.1:{self.config.guest_port}-:22"
        vm_identity = shlex.join([image or "", image_format, nic, ifs or "", nic_options, "serial-socket"])
        result = self.remote(self.host_workspace() + VM_STATE + f"""
command -v qemu-system-x86_64 >/dev/null || {{ echo 'qemu-system-x86_64 is missing.' >&2; exit 72; }}
pilot_version qemu qemu-system-x86_64 --version
{require_disk}
{require_kernel}
identity={shlex.quote(vm_identity)}
if vm_running; then
    test "$(cat "$vm_dir/image")" = "$identity" || exit 73
    echo reused
else
    rm -f -- "$vm_dir/qemu.pid" "$vm_dir/serial.sock"
    umask 077
    pilot_exec timeout 15s qemu-system-x86_64 -daemonize -display none -monitor none \\
        -machine pc -accel tcg -cpu max -smp 2 -m 2048 -snapshot \\
        {disk} {kernel} \\
        -nic {shlex.quote(nic_options)} \\
        -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \\
        -chardev "socket,id=pilotserial,path=$vm_dir/serial.sock,server=on,wait=off,logfile=$vm_dir/serial.log,logappend=off" \\
        -serial chardev:pilotserial -pidfile "$vm_dir/qemu.pid" 9>&-
    printf '%s\n' "$identity" > "$vm_dir/image"
    echo started
fi
""", timeout=35, toolchain=True)
        if not ssh_forward:
            guest = CommandResult(76, "", "Guest SSH forwarding is disabled for this boot.")
        else:
            guest_check = self.guest_command("uname -s -r", 4)
            guest = self.remote(f"""
end=$((SECONDS + {wait}))
until {guest_check}; do
    if (( SECONDS >= end )); then exit 76; fi
    sleep 1
done
""", timeout=wait + 12, check=False)
        serial_wait = ""
        if image is None or serial_marker is not None:
            ready = (f"grep -aqF -- {shlex.quote(serial_marker)} {SERIAL_LOG}" if serial_marker is not None
                     else f"test -s {SERIAL_LOG}")
            serial_wait = f"""end=$((SECONDS + {wait}))
until {ready} || (( SECONDS >= end )); do sleep 0.2; done
"""
            marker_check = f"if {ready}; then echo seen; else echo pending; fi\n"
        else:
            marker_check = ""
        console_check = f"if grep -aqF -- {CONSOLE_MARKER} {SERIAL_LOG}; then echo console=yes; else echo console=no; fi\n"
        serial = self.remote(self.host_workspace() + serial_wait + console_check + marker_check
                             + f"tail -c {MAX_OUTPUT_BYTES - 256} -- {SERIAL_LOG}",
                             timeout=wait + 12, toolchain=True)
        serial_tail = serial.stdout
        marker_seen = None
        console_status, _, remaining = serial_tail.partition("\n")
        serial_ready = console_status == "console=yes"
        if console_status in ("console=yes", "console=no"):
            serial_tail = remaining
        if serial_wait:
            status, _, serial_tail = serial_tail.partition("\n")
            if serial_marker is not None:
                marker_seen = status == "seen"
        return {"image": image, "image_format": image_format, "ifs": ifs, "nic": nic,
                "location": "build_host", "reused": result.stdout == "reused", "serial_log": SERIAL_LOG,
                "serial_capture": serial_tail, "serial_tail": "\n".join(serial_tail.splitlines()[-25:]),
                "serial_marker_seen": marker_seen, "guest_ready": guest.returncode == 0 or serial_ready,
                "guest_ssh": guest.returncode == 0, "serial_ready": serial_ready,
                "guest": guest.stdout, "guest_diagnostic": guest.stderr if guest.returncode else ""}

    def ssh_ready(self) -> bool:
        try:
            self.guest("true", 4)
        except PilotError as exc:
            if exc.code != "guest_ssh_unavailable":
                raise
            return False
        return True

    def serial_action(self, action: str, name: str, args: list[str], timeout: int, artifact: str | None = None) -> dict:
        helper = Path(__file__).with_name("serial_console.py").read_text(encoding="utf-8")
        request = json.dumps({"name": name, "args": args, "timeout": timeout})
        command = shlex.join(["python3", "-c", helper, SERIAL_SOCKET, action, request])
        redirect = ""
        artifact_check = ""
        if artifact is not None:
            artifact = relative_path(artifact)
            artifact_check = f"inside_workspace ./{artifact}\ntest -f ./{artifact} && test -x ./{artifact} || exit 66\n"
            redirect = f" < ./{artifact}"
        result = self.remote(self.host_workspace() + VM_STATE + f"""
vm_running && test -S {SERIAL_SOCKET} && grep -aqF -- {CONSOLE_MARKER} {SERIAL_LOG} || {{
    echo 'Boot a Pilot-managed VM with a serial shell that announces {CONSOLE_MARKER}.' >&2
    exit 79
}}
{artifact_check}
pilot_exec {command}{redirect}
""", timeout=timeout + 18, toolchain=True)
        if self.dry_run:
            return {}
        try:
            return json.loads(result.stdout)
        except ValueError as exc:
            raise PilotError("invalid_guest_response", "Serial console returned an invalid result.") from exc

    def deploy(self, artifact: str, name: str | None = None) -> dict[str, Any]:
        artifact = relative_path(artifact)
        name = program_name(name if name is not None else Path(artifact).name)
        # One build-host copy is shared with /work in the QNX toolchain container.
        install = f"""
umask 077
mkdir -p {GUEST_DIR}
tmp=$(mktemp {GUEST_DIR}/.deploy.XXXXXXXX)
trap 'rm -f "$tmp"' EXIT
cat > "$tmp"
chmod 700 "$tmp"
mv -f "$tmp" {GUEST_DIR}/{name}
"""
        use_ssh = self.ssh_ready()
        if use_ssh:
            self.remote(self.host_workspace(toolchain=False) + f"""
inside_workspace ./{artifact}
test -f ./{artifact} && test -x ./{artifact} || {{ echo 'Build executable missing: {artifact}' >&2; exit 66; }}
{self.guest_command(install, 20)} < ./{artifact}
""", timeout=30)
        if self.dry_run or not use_ssh:
            self.serial_action("deploy", name, [], 180, artifact)
        return {"artifact": artifact, "name": name, "guest_path": f"{GUEST_DIR}/{name}",
                "guest_channel": "ssh" if use_ssh else "serial"}

    def run(self, name: str, args: list[str], timeout: int) -> dict[str, Any]:
        name = program_name(name)
        command = shlex.join([f"./{name}", *args])
        if not self.ssh_ready():
            data = self.serial_action("run", name, args, timeout)
            if data["exit_code"]:
                raise PilotError("guest_program_failed", f"{name} exited with status {data['exit_code']} on QNX.",
                                 **data, guest_channel="serial")
            return {"name": name, "args": args, "guest_channel": "serial", **data}
        result = self.guest(f"""
if ! test -x {GUEST_DIR}/{name}; then echo 'Deploy {name} to the guest first.' >&2; exit 78; fi
cd {GUEST_DIR}
command -v timeout >/dev/null || {{ echo 'Enable the timeout utility in the QNX toybox package.' >&2; exit 78; }}
status=0
timeout -k 2s {timeout}s {command} || status=$?
printf '\\nQNX_PILOT_EXIT=%s\\n' "$status" >&2
""", timeout + 8)
        if self.dry_run:
            self.serial_action("run", name, args, timeout)
            return {}
        stderr, marker, status = ("\n" + result.stderr).rpartition("\nQNX_PILOT_EXIT=")
        stderr = stderr.removeprefix("\n")
        if not marker or not status.isascii() or not status.isdecimal():
            raise PilotError("invalid_guest_response", "Guest command did not return its exit status.", stderr=result.stderr)
        exit_code = int(status)
        if exit_code:
            raise PilotError("guest_program_failed", f"{name} exited with status {exit_code} on QNX.",
                             exit_code=exit_code, stdout=result.stdout, stderr=stderr)
        return {"name": name, "args": args, "exit_code": exit_code, "stdout": result.stdout, "stderr": stderr,
                "guest_channel": "ssh"}

    def slog2(self, lines: int) -> dict[str, Any]:
        result = self.guest(f"""
command -v slog2info >/dev/null || {{ echo 'The guest image lacks slog2info.' >&2; exit 78; }}
tmp=$(mktemp /tmp/pilot-slog.XXXXXXXX)
trap 'rm -f "$tmp"' EXIT
slog2info > "$tmp"
tail -n {lines} "$tmp"
""", 10)
        return {"lines": result.stdout.splitlines()}

    def latency(self, name: str, samples: int, period_us: int, timeout: int) -> dict[str, Any]:
        result = self.run(name, [str(samples), str(period_us)], timeout)
        if self.dry_run:
            return {}
        output = result["stdout"]
        return {"probe": name, "guest_channel": result["guest_channel"], **parse_probe(output, samples, period_us)}

    def trace(self, seconds: int, output: str) -> dict[str, Any]:
        capture = f"""
command -v tracelogger >/dev/null || {{ echo 'The guest image lacks tracelogger.' >&2; exit 78; }}
tmp=$(mktemp -d /tmp/pilot-trace.XXXXXXXX)
trap 'rm -rf "$tmp"' EXIT
tracelogger -n0 -s {seconds} -S 8M -f "$tmp/trace.kev" >&2 || {{
    echo 'tracelogger requires an instrumented QNX kernel and permission to trace.' >&2
    exit 78
}}
test -s "$tmp/trace.kev"
cat "$tmp/trace.kev"
"""
        result = self.remote(
            self.host_workspace(toolchain=False) + self.prepare_output(output) + f"""
trap 'rm -f -- "$outtmp"' EXIT
{self.guest_command(capture, seconds + 10)} > "$outtmp"
test -s "$outtmp"
wc -c < "$outtmp"
mv -fT -- "$outtmp" "$output"
""", timeout=seconds + 20,
        )
        if self.dry_run:
            return {}
        try:
            size = int(result.stdout.strip())
        except ValueError as exc:
            raise PilotError("invalid_guest_response", "Trace capture did not report an artifact size.",
                             stdout=result.stdout, stderr=result.stderr) from exc
        return {"artifact": output, "location": "build_host", "duration_seconds": seconds,
                "bytes": size, "stderr": result.stderr}

    def stop(self) -> dict[str, Any]:
        result = self.remote(self.host_workspace() + VM_STATE + """
if command -v qemu-system-x86_64 >/dev/null; then pilot_version qemu qemu-system-x86_64 --version; fi
if vm_running; then
    pilot_exec kill "$pid"
    for attempt in {1..30}; do
        if ! vm_running; then break; fi
        sleep 0.2
    done
    if vm_running; then echo 'QEMU did not exit after SIGTERM.' >&2; exit 75; fi
    rm -f -- "$vm_dir/qemu.pid"
    echo stopped
else
    echo idle
fi
""", timeout=25, toolchain=True)
        return {"stopped": result.stdout == "stopped"}
