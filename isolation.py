"""A fixed parser command runs in a separate macOS sandbox with no ledger access."""

import json
import os
import socket
import struct
import subprocess
import sys
import threading
from pathlib import Path

from engine import check

LOCK = threading.Lock()


def packet(sock, maxsize):
    def receive(n):
        out = bytearray()
        while len(out) < n:
            chunk = sock.recv(n - len(out))
            if not chunk:
                raise EOFError
            out.extend(chunk)
        return bytes(out)

    size = struct.unpack("!I", receive(4))[0]
    check(size <= maxsize)
    return receive(size)


def send(sock, body):
    sock.sendall(struct.pack("!I", len(body)) + body)


def parse_isolated(file, mapping, options=None):
    with LOCK, socket.socket(fileno=os.dup(int(os.environ["MM_PARSER_FD"]))) as sock:
        sock.settimeout(10)
        send(
            sock, json.dumps(dict(file=file, mapping=mapping, options=options)).encode()
        )
        body = packet(sock, 12_000_000)
        check(body, "Unsupported file or parser limit exceeded")
        return json.loads(body)


def allow(path):
    return json.dumps(str(Path(path).resolve()))


def profile(read, write=(), web=False, port=8742):
    # Deny-by-default for files, network, child processes and task inspection.
    reads = " ".join("(subpath " + allow(p) + ")" for p in read)
    writes = " ".join("(subpath " + allow(p) + ")" for p in write)
    return f"""(version 1)
    (deny default) (import "system.sb")
    (allow process-exec (subpath {allow(sys.base_prefix)}))
    (allow sysctl-read)
    (allow file-read-metadata)
    (allow file-read* (subpath "/System") (subpath "/usr/lib") (subpath "/private/var/db/dyld")
      (subpath "/private/var/db/timezone") (subpath "/dev")
      (literal "/private/etc/localtime") (subpath "/Library/Apple")
      (subpath {allow(sys.base_prefix)}) (subpath {allow(sys.prefix)})
      (subpath "/opt/homebrew/Cellar/openssl@3")
      (subpath "/opt/homebrew/Cellar/sqlite")
      (subpath "/opt/homebrew/Cellar/xz")
      (subpath "/opt/homebrew/Cellar/mpdecimal")
      (subpath "/opt/homebrew/Cellar/expat")
      {reads} {writes})
    (allow file-write* (literal "/dev/null") {writes})
    {f'(allow network-bind network-inbound (local ip "localhost:{port}"))' if web else ""}
    """


def worker(sock, release, python):
    parser = release / "parser.py"
    policy = profile([parser, python.parent.parent])
    while True:
        try:
            payload = packet(sock, 3_500_000)
        except (EOFError, OSError):
            return
        try:
            p = subprocess.run(
                [
                    "/usr/bin/sandbox-exec",
                    "-p",
                    policy,
                    str(python),
                    "-I",
                    "-B",
                    str(parser),
                ],
                input=payload,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd="/",
                env={},
                timeout=7,
            )
            out = p.stdout if not p.returncode and len(p.stdout) <= 12_000_000 else b""
        except (OSError, subprocess.TimeoutExpired):
            out = b""
        try:
            send(sock, out)
        except OSError:
            return
