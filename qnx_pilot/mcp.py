"""MCP tool serving over newline-delimited stdio and local Streamable HTTP."""

import json
import logging
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, BinaryIO

from . import __version__
from .core import TOOLS, Pilot, json_bytes


PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
STRUCTURED_VERSIONS = PROTOCOL_VERSIONS[:2]
MAX_MESSAGE_BYTES = 1024 * 1024
MCP_TOOLS = {f"qnx_{name}": name for name in TOOLS}
RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "tool": {"type": "string"},
        "backend": {"enum": ["sim", "ssh"], "type": "string"},
        "simulated": {"type": "boolean"},
        "dry_run": {"type": "boolean"},
        "evidence": {"type": "string"},
        "ok": {"type": "boolean"},
        "data": {"type": "object"},
        "error": {
            "type": "object", "required": ["code", "message"],
            "properties": {"code": {"type": "string"}, "message": {"type": "string"}},
        },
    },
    "required": ["tool", "backend", "simulated", "ok"],
    "additionalProperties": False,
}


def rpc_error(request_id: str | int | None, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def rpc_result(request_id: str | int, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def reject_json_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


class McpServer:
    def __init__(self, pilot: Pilot):
        self.pilot = pilot
        self.stdio_version: str | None = None

    def handle(self, body: bytes, *, http_version: str | None = None) -> dict[str, Any] | None:
        try:
            message = json.loads(body.decode("utf-8"), parse_constant=reject_json_constant)
        except (ValueError, RecursionError):
            return rpc_error(None, -32700, "Parse error")
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return rpc_error(None, -32600, "Invalid request")
        request_id = message.get("id")
        method = message.get("method")
        if "id" in message and type(request_id) not in (int, str):
            return rpc_error(None, -32600, "Invalid request ID")
        if not isinstance(method, str):
            return rpc_error(request_id, -32600, "Invalid request method")
        if request_id is None:
            return None

        params = message.get("params", {})
        if not isinstance(params, dict):
            return rpc_error(request_id, -32602, "Params must be an object")
        if method == "initialize":
            requested = params.get("protocolVersion")
            if not isinstance(requested, str):
                return rpc_error(request_id, -32602, "protocolVersion must be a string")
            version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
            if http_version is None:
                self.stdio_version = version
            return rpc_result(request_id, {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "qnx-pilot", "version": __version__},
            })
        if method == "ping":
            return rpc_result(request_id, {})
        if method not in ("tools/list", "tools/call"):
            return rpc_error(request_id, -32601, f"Unknown method: {method}")

        version = http_version or self.stdio_version
        if version is None:
            return rpc_error(request_id, -32002, "Initialize the MCP server first")
        structured = version in STRUCTURED_VERSIONS
        if method == "tools/list":
            tools = []
            for name, tool_name in MCP_TOOLS.items():
                tool = TOOLS[tool_name]
                descriptor = {"name": name, "description": tool.description, "inputSchema": tool.input_schema()}
                if structured:
                    descriptor["outputSchema"] = RESULT_SCHEMA
                tools.append(descriptor)
            return rpc_result(request_id, {"tools": tools})

        name = params.get("name")
        if not isinstance(name, str) or name not in MCP_TOOLS:
            return rpc_error(request_id, -32602, "Unknown tool")
        try:
            outcome = self.pilot.call(MCP_TOOLS[name], params.get("arguments", {}))
            reply: dict[str, Any] = {
                "content": [{"type": "text", "text": json_bytes(outcome).decode().rstrip("\n")}],
                "isError": not outcome["ok"],
            }
            if structured:
                reply["structuredContent"] = outcome
        except Exception:
            logging.exception("Unexpected error in MCP tool %s", name)
            return rpc_error(request_id, -32603, "Internal server error")
        return rpc_result(request_id, reply)


def serve_stdio(server: McpServer, stdin: BinaryIO, stdout: BinaryIO) -> None:
    while line := stdin.readline(MAX_MESSAGE_BYTES + 1):
        if len(line) > MAX_MESSAGE_BYTES:
            while line and not line.endswith(b"\n"):
                line = stdin.readline(MAX_MESSAGE_BYTES + 1)
            reply = rpc_error(None, -32600, "Request exceeds the 1 MiB limit")
        else:
            reply = server.handle(line)
        if reply is not None:
            stdout.write(json_bytes(reply))
            stdout.flush()


def serve_http(server: McpServer, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def setup(self) -> None:
            self.request.settimeout(10)
            super().setup()

        def log_message(self, format: str, *args: Any) -> None:
            return

        def reply(self, status: int, body: dict[str, Any] | None = None) -> None:
            data = json_bytes(body) if body is not None else b""
            self.send_response(status)
            if body is not None:
                self.send_header("Content-Type", "application/json")
            if status == 405:
                self.send_header("Allow", "POST")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def validate_endpoint(self) -> bool:
            host = self.headers.get("Host")
            origin = self.headers.get("Origin")
            allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            if host not in allowed or (origin is not None and origin not in {f"http://{name}" for name in allowed}):
                self.reply(403)
                return False
            if self.path != "/mcp":
                self.reply(404)
                return False
            return True

        def do_GET(self) -> None:
            if self.validate_endpoint():
                self.reply(405)

        do_DELETE = do_GET

        def do_POST(self) -> None:
            if not self.validate_endpoint():
                return
            version = self.headers.get("MCP-Protocol-Version", "2025-03-26")
            if version not in PROTOCOL_VERSIONS:
                self.reply(400, rpc_error(None, -32600, "Unsupported MCP-Protocol-Version"))
                return
            if self.headers.get_content_type() != "application/json":
                self.reply(415)
                return
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                self.reply(411)
                return
            if not 0 <= length <= MAX_MESSAGE_BYTES:
                self.reply(413)
                return
            reply = server.handle(self.rfile.read(length), http_version=version)
            if reply is None:
                self.reply(202)
            else:
                self.reply(400 if reply.get("id") is None else 200, reply)

    with HTTPServer(("127.0.0.1", port), Handler) as httpd:
        print(f"QNX Pilot MCP listening at http://127.0.0.1:{httpd.server_port}/mcp", file=sys.stderr, flush=True)
        httpd.serve_forever()
