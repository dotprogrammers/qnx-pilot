"""Tool definitions, argument validation and the shared result format."""

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


TARGET = "ntox86_64"
QCC_VARIANT = "gcc_ntox86_64"
DEFAULT_DISK = "images/qnx8-x86_64.qcow2"
ASSETS = Path(__file__).resolve().parent
PATH_COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}\Z")
LIBRARY = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_+-]{0,63}\Z")


class PilotError(Exception):
    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(message)
        self.code = code
        self.details = details


def relative_path(value: str) -> str:
    """Use the same portable path syntax in the local checkout and SSH workspace."""
    if any(not PATH_COMPONENT.fullmatch(part) for part in value.split("/")):
        raise PilotError("invalid_path", f"Expected a workspace-relative path: {value!r}")
    return value


def program_name(value: str) -> str:
    if not PATH_COMPONENT.fullmatch(value):
        raise PilotError("invalid_arguments", f"Expected a program basename: {value!r}")
    return value


def library_name(value: str) -> str:
    if not LIBRARY.fullmatch(value):
        raise PilotError("invalid_arguments", f"Expected a library name without -l: {value!r}")
    return value


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()
        if not self.root.is_dir():
            raise PilotError("invalid_workspace", f"Workspace directory does not exist: {root}")

    def path(self, name: str) -> Path:
        path = self.root / relative_path(name)
        if not path.resolve().is_relative_to(self.root):
            raise PilotError("invalid_path", f"Path leaves the workspace: {name!r}")
        return path

    def file(self, name: str) -> Path:
        path = self.path(name)
        if not path.is_file():
            raise PilotError("file_not_found", f"Workspace file does not exist: {name}")
        return path

    def directory(self, name: str) -> Path:
        path = self.path(name)
        if not path.is_dir():
            raise PilotError("directory_not_found", f"Workspace directory does not exist: {name}")
        return path

    def output(self, name: str) -> Path:
        path = self.path(name)
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise PilotError("invalid_path", f"Output must be a regular file: {name}")
        return path


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.close()
            os.replace(temporary_path, path)
        finally:
            temporary_path.unlink(missing_ok=True)


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True) + "\n").encode()


def string(description: str, **constraints: Any) -> dict[str, Any]:
    return {"type": "string", "description": description, "minLength": 1, "maxLength": 512, **constraints}


def array(description: str, *, min_items: int = 0, **constraints: Any) -> dict[str, Any]:
    return {
        "type": "array", "description": description, "items": string("Argument", minLength=0),
        "minItems": min_items, "maxItems": 32, **constraints,
    }


def integer(description: str, default: int, minimum: int, maximum: int) -> dict[str, Any]:
    return {
        "type": "integer", "description": description, "default": default,
        "minimum": minimum, "maximum": maximum,
    }


@dataclass(frozen=True)
class Tool:
    description: str
    properties: dict[str, Any]
    required: tuple[str, ...] = ()

    def input_schema(self) -> dict[str, Any]:
        return {
            "type": "object", "properties": self.properties,
            "required": list(self.required), "additionalProperties": False,
        }


TOOLS = {
    "doctor": Tool("Check the QNX SDP 8.0 x86_64 compiler, mkifs, QEMU and guest SSH.", {}),
    "build": Tool("Compile and link workspace sources for QNX 8.0 with qcc.", {
        "sources": array("Workspace-relative C source paths.", min_items=1),
        "output": string("Workspace-relative executable artifact path."),
        "include_dirs": array("Workspace-relative directories containing project headers.", default=[]),
        "libraries": array("QNX library names without the -l prefix, e.g. slog2.", default=[]),
    }, ("sources", "output")),
    "mkifs": Tool("Create a QNX 8.0 image filesystem from a buildfile.", {
        "buildfile": string("Workspace-relative QNX buildfile path."),
        "output": string("Workspace-relative IFS artifact path, typically ending in .ifs."),
    }, ("buildfile", "output")),
    "boot": Tool("Start a headless QNX 8.0 x86_64 VM and return its serial log location and tail.", {
        "image": string(f"Workspace-relative QNX disk path. With no disk or IFS, uses {DEFAULT_DISK}."),
        "image_format": string("Format of the bootable disk image.", enum=["qcow2", "raw", "vmdk"], default="qcow2"),
        "ifs": string("Optional QNX x86_64 Multiboot IFS, e.g. ifs.bin from mkqnximage."),
        "nic": string("QEMU network device supported by the guest image.", enum=["virtio", "e1000"], default="virtio"),
        "wait": integer("Seconds to wait for guest SSH or standalone IFS serial output.", 10, 0, 60),
        "serial_marker": string("Optional serial log text to wait for when checking boot."),
        "guest_ssh": string("Enable guest SSH forwarding in auto mode for disk boots, or explicitly on or off.",
                            enum=["auto", "on", "off"], default="auto"),
    }),
    "deploy": Tool("Copy a built executable to the running QNX guest.", {
        "artifact": string("Workspace-relative path of the qcc executable artifact."),
        "name": string("Guest program basename. Defaults to the artifact basename."),
    }, ("artifact",)),
    "run": Tool("Run a deployed program on the QNX guest and return its output.", {
        "name": string("Deployed program basename."),
        "args": array("Literal arguments passed to the guest program.", default=[]),
        "timeout": integer("Execution timeout in seconds.", 20, 1, 120),
    }, ("name",)),
    "slog2": Tool("Read the most recent lines from the QNX guest's slog2info output.", {
        "lines": integer("Maximum number of log lines returned.", 20, 1, 200),
    }),
    "latency": Tool("Measure periodic wake-up jitter with the deployed QNX ClockCycles probe.", {
        "name": string("Guest basename of the probe.", default="clockcycles-probe"),
        "samples": integer("Number of wake-up samples.", 1000, 1, 10000),
        "period_us": integer("Target wake-up period in microseconds.", 1000, 100, 10000),
        "timeout": integer("Probe timeout in seconds.", 20, 1, 120),
    }),
    "trace": Tool("Record a bounded QNX kernel-event trace to a .kev artifact.", {
        "seconds": integer("Capture duration in seconds.", 2, 1, 10),
        "output": string("Workspace-relative trace artifact path.", default="build/qnx.kev"),
    }),
    "stop": Tool("Stop the QEMU instance that QNX Pilot started.", {}),
}


def build_command(sources: list[str], output: str, include_dirs: list[str], libraries: list[str]) -> list[str]:
    return [
        "qcc", f"-V{QCC_VARIANT}", "-o", output,
        *(f"-I./{relative_path(path)}" for path in include_dirs),
        *(f"./{relative_path(path)}" for path in sources),
        *(f"-l{library_name(name)}" for name in libraries),
    ]


def boot_disk(image: str | None, ifs: str | None) -> str | None:
    if image is None:
        return DEFAULT_DISK if ifs is None else None
    if image.lower().endswith(".ifs"):
        raise PilotError("invalid_image", "Supply a VM disk with image and a Multiboot IFS with ifs.")
    return relative_path(image)


def validate_value(name: str, schema: dict[str, Any], value: Any) -> None:
    kind = schema["type"]
    expected = {"string": str, "integer": int, "array": list}[kind]
    if type(value) is not expected:
        raise PilotError("invalid_arguments", f"{name} must be of type {kind}.")

    if kind == "string":
        if not schema["minLength"] <= len(value) <= schema["maxLength"]:
            raise PilotError("invalid_arguments", f"{name} has an invalid length.")
        if any(ord(ch) < 32 or 0x7F <= ord(ch) <= 0x9F or 0xD800 <= ord(ch) <= 0xDFFF for ch in value):
            raise PilotError("invalid_arguments", f"{name} contains invalid characters.")
        if "enum" in schema and value not in schema["enum"]:
            raise PilotError("invalid_arguments", f"{name} must be one of {', '.join(schema['enum'])}.")
    elif kind == "integer":
        if not schema["minimum"] <= value <= schema["maximum"]:
            raise PilotError("invalid_arguments", f"{name} must be between {schema['minimum']} and {schema['maximum']}.")
    else:
        if not schema["minItems"] <= len(value) <= schema["maxItems"]:
            raise PilotError("invalid_arguments", f"{name} has an invalid number of items.")
        for index, item in enumerate(value):
            validate_value(f"{name}[{index}]", schema["items"], item)


def validated_arguments(tool: Tool, arguments: Any) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise PilotError("invalid_arguments", "Tool arguments must be a JSON object.")
    unknown = arguments.keys() - tool.properties.keys()
    if unknown:
        raise PilotError("invalid_arguments", f"Unknown argument: {min(unknown)}")
    for name in tool.required:
        if name not in arguments:
            raise PilotError("invalid_arguments", f"Missing required argument: {name}")

    checked = {}
    for name, spec in tool.properties.items():
        if name in arguments:
            validate_value(name, spec, arguments[name])
            checked[name] = arguments[name]
        elif "default" in spec:
            checked[name] = spec["default"]
    return checked


class Pilot:
    def __init__(self, backend: Any):
        self.backend = backend

    def call(self, name: str, arguments: Any) -> dict[str, Any]:
        from .evidence import Evidence, active

        dry_run = getattr(self.backend, "dry_run", False)
        result = {"tool": name, "backend": self.backend.name, "simulated": self.backend.name == "sim",
                  "dry_run": dry_run}
        try:
            receipt = Evidence(self.backend.workspace.root)
        except (PilotError, OSError) as exc:
            return {**result, "ok": False, "error": {"code": "evidence_unavailable", "message": str(exc)}}
        token = active.set(receipt)
        try:
            outcome = {**result, **self.invoke(name, arguments)}
        finally:
            active.reset(token)
        if dry_run and outcome["ok"]:
            outcome["data"] = {"planned_ssh": receipt.commands}
        try:
            return receipt.save(arguments, outcome, dry_run)
        except (PilotError, OSError) as exc:
            return {**result, "ok": False, "error": {
                "code": "evidence_write_failed", "message": str(exc), "operation_result": outcome,
            }}

    def invoke(self, name: str, arguments: Any) -> dict[str, Any]:
        try:
            tool = TOOLS.get(name)
            if tool is None:
                raise PilotError("unknown_tool", f"Unknown tool: {name}")
            data = getattr(self.backend, name)(**validated_arguments(tool, arguments))
        except PilotError as exc:
            return {"ok": False, "error": {"code": exc.code, "message": str(exc), **exc.details}}
        except OSError as exc:
            return {"ok": False, "error": {"code": "io_error", "message": str(exc)}}
        return {"ok": True, "data": data}
