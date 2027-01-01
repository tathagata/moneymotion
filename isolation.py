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


def parse_isolated(file, mapping, options=None, mode=None):
    with LOCK, socket.socket(fileno=os.dup(int(os.environ["MM_PARSER_FD"]))) as sock:
        sock.settimeout(10)
        request = dict(file=file, mapping=mapping, options=options)
        if mode:
            request["mode"] = mode
        send(sock, json.dumps(request).encode())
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


EXTRACT_LOCK = threading.Lock()
EXTRACT_TIMEOUT = 300


def extract_isolated(text, hints):
    """Send masked text to the sandboxed AI extractor child via the supervisor."""
    with (
        EXTRACT_LOCK,
        socket.socket(fileno=os.dup(int(os.environ["MM_EXTRACTOR_FD"]))) as sock,
    ):
        sock.settimeout(EXTRACT_TIMEOUT + 10)
        send(sock, json.dumps(dict(text=text, hints=hints)).encode())
        body = packet(sock, 9_000_000)
        return json.loads(body) if body else {"error": "unavailable"}


def extractor_profile(release, python, aws):
    # Same deny-by-default base. Adds: read ~/.aws (config, SSO token cache), write only
    # the SSO token cache (refresh), DNS via mDNSResponder and outbound TCP 443. No
    # access to the ledger, keys, snapshots or the rest of the release.
    base = profile(
        [release / "extractor.py", release / "parser.py", python.parent.parent, aws]
    )
    return (
        base
        + f"""
    (allow file-write* (subpath {allow(aws / "sso" / "cache")}))
    (allow network-outbound (literal "/private/var/run/mDNSResponder"))
    (allow network-outbound (remote tcp "*:443"))
    (allow file-read* (literal "/private/etc/hosts") (literal "/private/etc/resolv.conf")
      (subpath "/private/etc/ssl") (subpath "/private/var/db/mds") {trust_store()})
    """
    )


def trust_store():
    """Read-only access to the CA bundle this Python's OpenSSL actually uses."""
    import ssl

    paths = ssl.get_default_verify_paths()
    found = set()
    for path in (
        paths.openssl_cafile,
        paths.openssl_capath,
        paths.cafile,
        paths.capath,
    ):
        if path and Path(path).exists():
            found.update({Path(path), Path(path).resolve()})
    return " ".join(
        f"(subpath {allow(p)})" if p.is_dir() else f"(literal {allow(p)})"
        for p in sorted(found)
    )


def extractor_worker(sock, release, python, config, home):
    aws = Path(home) / ".aws"
    policy = extractor_profile(release, python, aws)
    env = {
        "HOME": str(home),
        "AWS_CONFIG_FILE": str(aws / "config"),
        "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
        "AWS_PROFILE": config["profile"],
        "AWS_EC2_METADATA_DISABLED": "true",
        "MM_EXTRACTOR_URL": config["url"],
        "MM_EXTRACTOR_REGION": config["region"],
    }
    while True:
        try:
            payload = packet(sock, 1_000_000)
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
                    str(release / "extractor.py"),
                ],
                input=payload,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd="/",
                env=env,
                timeout=EXTRACT_TIMEOUT,
            )
            out = p.stdout if not p.returncode and len(p.stdout) <= 9_000_000 else b""
        except (OSError, subprocess.TimeoutExpired):
            out = b""
        try:
            send(sock, out)
        except OSError:
            return


def extractor_config(path):
    """Owner-only JSON {"url", "region", "profile"}; absent means the feature is off."""
    import re
    import stat

    path = Path(path)
    if not path.exists():
        return None
    info = path.lstat()
    check(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o077
        and info.st_size <= 4096,
        "extractor.json must be a regular owner-only file",
    )
    config = json.loads(path.read_text())
    check(isinstance(config, dict) and set(config) == {"url", "region", "profile"})
    region = config["region"]
    check(
        isinstance(region, str)
        and re.fullmatch(r"[a-z]{2}(-gov)?-[a-z]+-\d", region)
        and isinstance(config["url"], str)
        and re.fullmatch(
            r"https://[a-z0-9]{20,64}\.lambda-url\."
            + re.escape(region)
            + r"\.on\.aws/?",
            config["url"],
        )
        and isinstance(config["profile"], str)
        and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", config["profile"]),
        "Invalid extractor.json",
    )
    return config
