"""Small standalone helper executed by Python on the QEMU build host."""

import base64
import hashlib
import json
import shlex
import socket
import sys
import time
from uuid import uuid4


MAX_ARTIFACT = 512 * 1024
MAX_OUTPUT = 60 * 1024


class Console:
    def __init__(self, connection):
        self.connection = connection
        self.buffer = b""

    def read_until(self, marker, deadline):
        while marker not in self.buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Guest serial response timed out.")
            self.connection.settimeout(remaining)
            data = self.connection.recv(8192)
            if not data:
                raise ConnectionError("QEMU closed its serial connection.")
            self.buffer = (self.buffer + data.replace(b"\r", b""))[-MAX_OUTPUT:]
        before, self.buffer = self.buffer.split(marker, 1)
        return before

    def command(self, command, deadline):
        token = uuid4().hex[:16]
        start = f"\nS{token}\n".encode()
        end = f"\nE{token}:".encode()
        # Split the marker in the command so a terminal echo cannot match it.
        line = (
            f"printf '\\nS%s\\n' {token}; ( {command} ); "
            f"printf '\\nE%s:%s\\n' {token} \"$?\"\n"
        ).encode()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Guest serial response timed out.")
        self.connection.settimeout(remaining)
        self.connection.sendall(line)
        self.read_until(start, deadline)
        output = self.read_until(end, deadline).decode("utf-8", errors="replace")
        status = self.read_until(b"\n", deadline)
        if not status.isdigit():
            raise ValueError("Invalid completion status from the guest serial console.")
        return int(status), output.strip("\n")

    def require(self, command, deadline):
        status, output = self.command(command, deadline)
        if status:
            raise ValueError(f"Guest serial command exited with status {status}: {output}")
        return output

    def upload(self, data, destination, deadline):
        # Keep each tty line below the guest's canonical input limit. Decode
        # whole blocks in one shell command to avoid one process per line on TCG.
        # The delimiter contains an underscore, outside the base64 alphabet.
        path = shlex.quote(destination)
        block = 3 * 1024
        for offset in range(0, len(data), block):
            encoded = base64.encodebytes(data[offset:offset + block]).decode("ascii")
            redirect = ">>" if offset else ">"
            self.require(
                f"umask 077; base64 -d {redirect} {path} <<'PILOT_EOF'\n{encoded}PILOT_EOF\n",
                deadline,
            )


def operate(socket_path, action, name, args, timeout, payload):
    deadline = time.monotonic() + timeout
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(min(4, timeout))
        connection.connect(socket_path)
        console = Console(connection)
        version = console.require("uname -s; uname -r", min(deadline, time.monotonic() + 10))
        release = version.splitlines()
        if len(release) != 2 or release[0] != "QNX" or not (release[1] == "8.0" or release[1].startswith("8.0.")):
            raise ValueError("The serial shell did not identify itself as QNX 8.0.")
        print(f"QNX_PILOT_VERSION guest {release[0]} {release[1]}", file=sys.stderr)
        console.require("umask 077; mkdir -p /tmp/qnx-pilot", deadline)
        temporary = "/tmp/.pilot-" + uuid4().hex[:8]
        destination = shlex.quote(f"/tmp/qnx-pilot/{name}")
        try:
            if action == "deploy":
                if not payload or len(payload) > MAX_ARTIFACT:
                    raise ValueError(f"Serial deploy supports artifacts up to {MAX_ARTIFACT} bytes.")
                console.upload(payload, temporary, deadline)
                # Detect dropped UART bytes before installing the program.
                checksum = console.require(f"sha1sum {temporary}", deadline).split()
                if not checksum or checksum[0] != hashlib.sha1(payload, usedforsecurity=False).hexdigest():
                    raise ValueError("Serial transfer checksum mismatch.")
                console.require(f"chmod 700 {temporary} && mv -f {temporary} {destination}", deadline)
                return {"bytes": len(payload)}
            script = "cd /tmp/qnx-pilot || exit\nexec " + shlex.join([f"./{name}", *args]) + "\n"
            console.upload(script.encode(), temporary, deadline)
            run_time = max(1, int(deadline - time.monotonic()) - 2)
            status, output = console.command(f"timeout -k 2s {run_time}s ksh {temporary} </dev/null", deadline)
            return {"exit_code": status, "stdout": output, "stderr": ""}
        finally:
            try:
                console.command(f"rm -f {temporary}", time.monotonic() + 2)
            except (OSError, ValueError):
                pass


if __name__ == "__main__":
    try:
        path, action, request = sys.argv[1:]
        options = json.loads(request)
        data = sys.stdin.buffer.read(MAX_ARTIFACT + 1) if action == "deploy" else b""
        print(json.dumps(operate(path, action, **options, payload=data)))
    except (OSError, ValueError) as exc:
        print(f"QNX serial console: {exc}", file=sys.stderr)
        sys.exit(79)
