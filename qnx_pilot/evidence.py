"""Per-call evidence for both CLI and MCP requests."""

from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import __version__
from .core import PilotError, atomic_write, json_bytes


active = ContextVar("pilot_evidence", default=None)


class Evidence:
    def __init__(self, root: Path):
        self.root = root
        self.directory = root / ".qnx-pilot" / "evidence"
        if not self.directory.resolve().is_relative_to(root):
            raise PilotError("invalid_path", "Evidence directory leaves the workspace.")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.started = datetime.now(timezone.utc)
        self.identifier = self.started.strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex
        self.commands = []

    def save(self, arguments, result, dry_run):
        path = self.directory / f"{self.identifier}.json"
        snapshot = None
        serial = result.get("data", {}).pop("serial_capture", None)
        if serial is None:
            serial = result.get("data", {}).get("serial_tail")
        if serial is not None and not dry_run:
            log = path.with_suffix(".serial.log")
            atomic_write(log, serial.encode("utf-8"))
            snapshot = log.relative_to(self.root).as_posix()
        relative = path.relative_to(self.root).as_posix()
        result["evidence"] = relative
        document = {
            "schema_version": 1,
            "pilot_version": __version__,
            "started_at": self.started.isoformat(),
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "mode": "dry_run" if dry_run else ("simulated" if result["simulated"] else "ssh"),
            "target": {"os": "QNX 8.0", "architecture": "x86_64"},
            "arguments": arguments,
            "commands": self.commands,
            "serial_snapshot": snapshot,
            "result": result,
        }
        if result["simulated"]:
            document["fixture"] = {"target_release": "8.0", "executed_real_tools": False}
        atomic_write(path, json_bytes(document))
        return result
