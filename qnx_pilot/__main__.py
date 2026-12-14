"""Command-line entry point for QNX Pilot."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .core import TOOLS, Pilot, PilotError, Workspace
from .mcp import McpServer, serve_http, serve_stdio
from .sim import SimBackend
from .ssh import SshBackend, SshConfig


ARRAY_OPTIONS = {"sources": "source", "include_dirs": "include-dir", "libraries": "library", "args": "arg"}


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(prog="qnx-pilot", description="Agent tools for QNX 8.0 x86_64 development.")
    command.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    command.add_argument("--backend", choices=("sim", "ssh"), default=os.getenv("QNX_PILOT_BACKEND", "sim"))
    command.add_argument("--workspace", type=Path, default=Path.cwd(), help="Local checkout or working directory.")
    command.add_argument("--dry-run", action="store_true", help="Print the exact SSH argv without connecting.")
    tools = command.add_subparsers(required=True, dest="tool")
    for name, tool in TOOLS.items():
        sub = tools.add_parser(name, help=tool.description, description=tool.description)
        for key, schema in tool.properties.items():
            options = {"dest": key, "required": key in tool.required, "default": argparse.SUPPRESS,
                       "help": schema["description"]}
            if "default" in schema and schema["default"] != []:
                options["help"] += f" Default: {schema['default']}."
            if schema["type"] == "array":
                options.update(action="append", metavar="VALUE")
                options["help"] += " Repeat to add values."
            if schema["type"] == "integer":
                options.update(type=int)
            if "enum" in schema:
                options.update(choices=schema["enum"])
            sub.add_argument(f"--{ARRAY_OPTIONS.get(key, key.replace('_', '-'))}", **options)

    mcp = tools.add_parser("mcp", help="Serve the same tools over MCP.")
    mcp.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    mcp.add_argument("--port", type=int, default=8765, help="Loopback port for HTTP transport.")
    return command


def main(argv: list[str] | None = None) -> int:
    command = parser()
    args = vars(command.parse_args(argv))
    tool = args.pop("tool")
    backend_name = args.pop("backend")
    dry_run = args.pop("dry_run")
    if dry_run and backend_name != "ssh":
        command.error("--dry-run requires --backend ssh")
    try:
        workspace = Workspace(args.pop("workspace"))
        if backend_name == "ssh":
            backend = SshBackend(workspace, SshConfig.from_environment(), dry_run=dry_run)
        elif backend_name == "sim":
            backend = SimBackend(workspace)
        else:
            command.error("QNX_PILOT_BACKEND must be sim or ssh")
        pilot = Pilot(backend)
        if tool == "mcp":
            server = McpServer(pilot)
            if args["transport"] == "stdio":
                serve_stdio(server, sys.stdin.buffer, sys.stdout.buffer)
            else:
                if not 0 <= args["port"] <= 65535:
                    command.error("HTTP port must be between 0 and 65535")
                serve_http(server, args["port"])
            return 0
        result = pilot.call(tool, args)
        print(json.dumps(result, indent=2, ensure_ascii=True, allow_nan=False))
        return 0 if result["ok"] else 1
    except (PilotError, OSError) as exc:
        print(f"qnx-pilot: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
