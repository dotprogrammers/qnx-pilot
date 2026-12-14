import http.client
import json
import select
import socket
import subprocess
import sys
import tempfile
import unittest

from qnx_pilot.core import TOOLS


CURRENT_VERSION = "2025-11-25"


def request(method, request_id=None, params=None):
    message = {"jsonrpc": "2.0", "method": method}
    if request_id is not None:
        message["id"] = request_id
    if params is not None:
        message["params"] = params
    return message


def initialize(version=CURRENT_VERSION):
    return request("initialize", 1, {"protocolVersion": version, "capabilities": {},
                                     "clientInfo": {"name": "pilot-test", "version": "1.0"}})


class McpTransportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.command = [sys.executable, "-m", "qnx_pilot", "--workspace", directory.name, "--backend", "sim", "mcp"]

    def stdio(self, *messages):
        input_text = "\n".join(json.dumps(message) if isinstance(message, dict) else message for message in messages)
        result = subprocess.run(self.command, input=input_text + "\n", text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_stdio_handshake_schema_and_tool_errors(self):
        responses = self.stdio(
            initialize(), request("notifications/initialized"),
            request("tools/list", 2), request("ping", "ping-id"),
            request("tools/call", 3, {"name": "qnx_doctor", "arguments": {}}),
            request("tools/call", 4, {"name": "qnx_trace", "arguments": {"seconds": "2"}}),
            request("tools/call", 5, {"name": "doctor"}),
            request("bogus", 6), "{malformed",
        )
        self.assertEqual([reply["id"] for reply in responses], [1, 2, "ping-id", 3, 4, 5, 6, None])
        self.assertEqual(responses[0]["result"]["protocolVersion"], CURRENT_VERSION)
        self.assertIn("tools", responses[0]["result"]["capabilities"])
        tools = {value["name"]: value for value in responses[1]["result"]["tools"]}
        self.assertEqual(tools.keys(), {f"qnx_{name}" for name in TOOLS})
        self.assertEqual(tools["qnx_build"]["inputSchema"]["required"], ["sources", "output"])
        self.assertEqual(tools["qnx_trace"]["inputSchema"]["properties"]["seconds"]["type"], "integer")
        self.assertEqual(tools["qnx_doctor"]["outputSchema"]["type"], "object")
        outcome = responses[3]["result"]
        self.assertFalse(outcome["isError"])
        self.assertTrue(outcome["structuredContent"]["data"]["ready"])
        self.assertTrue(outcome["structuredContent"]["evidence"].startswith(".qnx-pilot/evidence/"))
        self.assertEqual(json.loads(outcome["content"][0]["text"]), outcome["structuredContent"])
        self.assertTrue(responses[4]["result"]["isError"])
        self.assertEqual(responses[4]["result"]["structuredContent"]["error"]["code"], "invalid_arguments")
        self.assertEqual([response["error"]["code"] for response in responses[5:]], [-32602, -32601, -32700])

    def test_legacy_negotiation_and_text_result(self):
        version = "2024-11-05"
        handshake, discovery, call = self.stdio(
            initialize(version), request("tools/list", 2), request("tools/call", 3, {"name": "qnx_doctor"}),
        )
        self.assertEqual(handshake["result"]["protocolVersion"], version)
        self.assertNotIn("outputSchema", discovery["result"]["tools"][0])
        self.assertNotIn("structuredContent", call["result"])
        self.assertTrue(json.loads(call["result"]["content"][0]["text"])["ok"])

    def test_uninitialized_stdio_call(self):
        (response,) = self.stdio(request("tools/list", 1))
        self.assertEqual(response["error"]["code"], -32002)

    def test_streamable_http_handshake_post_and_loopback_checks(self):
        try:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
        except PermissionError:
            self.skipTest("Loopback bind is blocked by the execution sandbox")
        with subprocess.Popen([*self.command, "--transport", "http", "--port", "0"],
                              stderr=subprocess.PIPE, text=True) as server:
            try:
                self.assertTrue(select.select([server.stderr], [], [], 5)[0], "HTTP server did not start")
                announcement = server.stderr.readline().strip()
                self.assertIn("http://127.0.0.1:", announcement)
                port = int(announcement.rsplit(":", 1)[1].split("/")[0])

                def send(method, payload=None, headers=None):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        conn.request(method, "/mcp", json.dumps(payload) if payload else None, {
                            "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                            **(headers or {}),
                        })
                        reply = conn.getresponse()
                        data = reply.read()
                        return reply.status, json.loads(data) if data else None
                    finally:
                        conn.close()

                status, handshake = send("POST", initialize())
                self.assertEqual(status, 200)
                self.assertEqual(handshake["result"]["protocolVersion"], CURRENT_VERSION)
                version = {"MCP-Protocol-Version": CURRENT_VERSION}
                self.assertEqual(send("POST", request("notifications/initialized"), version), (202, None))
                status, result = send("POST", request("tools/call", 4, {"name": "qnx_doctor"}), version)
                self.assertEqual(status, 200)
                self.assertTrue(result["result"]["structuredContent"]["ok"])
                self.assertEqual(send("GET"), (405, None))
                self.assertEqual(send("POST", initialize(), {"Origin": "https://outside.invalid"}), (403, None))
                self.assertEqual(send("POST", initialize(), {"Host": "outside.invalid"}), (403, None))
                self.assertEqual(send("POST", initialize(), {"MCP-Protocol-Version": "bad"})[0], 400)
            finally:
                server.terminate()
                server.wait(timeout=5)
