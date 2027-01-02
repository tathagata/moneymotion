"""Extractor provider config, child environment and the local-provider sandbox.

All data is synthetic. Nothing here reaches a real model server or AWS.
"""

import http.server
import json
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import isolation

ROOT = Path(__file__).resolve().parents[1]
URL = "https://abcdefghijklmnopqrstuvwxyz012345.lambda-url.us-east-1.on.aws/"
LEGACY = {"url": URL, "region": "us-east-1", "profile": "moneymotion-extractor"}
BEDROCK = dict(LEGACY, provider="bedrock")
LOCAL = {
    "provider": "local",
    "endpoint": "http://127.0.0.1:11434/v1",
    "model": "qwen3:32b",
}
macos = pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")


def load(tmp_path, body, mode=0o600, raw=None):
    path = tmp_path / "extractor.json"
    path.write_text(raw if raw is not None else json.dumps(body))
    os.chmod(path, mode)
    return isolation.extractor_config(path)


@pytest.mark.parametrize(
    "body, expected",
    [
        (LEGACY, BEDROCK),
        (BEDROCK, BEDROCK),
        (dict(BEDROCK, model="anthropic.claude-opus-5-5"), None),
        (dict(BEDROCK, model="openai.gpt-6-3-astra"), None),
        (dict(BEDROCK, model="openai.gpt-oss:120b-1.0"), None),
        (LOCAL, None),
        (dict(LOCAL, endpoint="http://127.0.0.1:11434/v1/"), None),
        (dict(LOCAL, endpoint="http://127.0.0.1:1024/v1"), None),
        (dict(LOCAL, endpoint="http://127.0.0.1:65535/v1"), None),
        (dict(LOCAL, endpoint="http://127.0.0.1:8743/v1"), None),
        (dict(LOCAL, model="mlx-community/Qwen3-32B-4bit"), None),
        (dict(LOCAL, model="q"), None),
        (dict(LOCAL, model="a" * 128), None),
    ],
)
def test_config_accepts(tmp_path, body, expected):
    assert load(tmp_path, body) == (expected or body)


@pytest.mark.parametrize(
    "body",
    [
        # Key sets: exactly one of the three shapes.
        dict(LEGACY, extra=1),
        dict(LEGACY, model="anthropic.claude-opus-5-5"),  # model needs provider
        dict(BEDROCK, extra=1),
        dict(BEDROCK, endpoint=LOCAL["endpoint"]),
        {k: v for k, v in BEDROCK.items() if k != "profile"},
        dict(LOCAL, extra=1),
        dict(LOCAL, url=URL),
        {"provider": "local", "endpoint": LOCAL["endpoint"]},
        {"provider": "local", "model": "qwen3:32b"},
        dict(LOCAL, provider="openai"),
        dict(BEDROCK, provider="Bedrock"),
        dict(BEDROCK, provider=None),
        {},
        [],
        "x",
        # Unchanged bedrock rules.
        dict(BEDROCK, url="https://example.com/"),
        dict(BEDROCK, region="eu-west-1"),
        dict(BEDROCK, profile="$(rm)"),
        dict(BEDROCK, profile="p" * 65),
        dict(BEDROCK, url=1),
        # Bedrock model ids.
        dict(BEDROCK, model="meta.llama4"),
        dict(BEDROCK, model="anthropic."),
        dict(BEDROCK, model="anthropic.ab"),
        dict(BEDROCK, model="Anthropic.claude-opus-5-5"),
        dict(BEDROCK, model="anthropic.Claude"),
        dict(BEDROCK, model="anthropic.-claude"),
        dict(BEDROCK, model="anthropic.claude opus"),
        dict(BEDROCK, model="anthropic.claude/../x"),
        dict(BEDROCK, model="anthropic.claude-opus\n"),
        dict(BEDROCK, model="openai." + "a" * 82),
        dict(BEDROCK, model=""),
        dict(BEDROCK, model=None),
        dict(BEDROCK, model=5),
        # Local endpoints: loopback IPv4, plain http, /v1 only, allowed ports only.
        dict(LOCAL, endpoint="http://127.0.0.1:8742/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:18742/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:1023/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:65536/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:99999/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:80/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:0/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:011434/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:/v1"),
        dict(LOCAL, endpoint="http://localhost:11434/v1"),
        dict(LOCAL, endpoint="http://example.com:11434/v1"),
        dict(LOCAL, endpoint="http://[::1]:11434/v1"),
        dict(LOCAL, endpoint="http://127.0.0.2:11434/v1"),
        dict(LOCAL, endpoint="http://0.0.0.0:11434/v1"),
        dict(LOCAL, endpoint="https://127.0.0.1:11434/v1"),
        dict(LOCAL, endpoint="HTTP://127.0.0.1:11434/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:11434"),
        dict(LOCAL, endpoint="http://127.0.0.1:11434/"),
        dict(LOCAL, endpoint="http://127.0.0.1:11434/v2"),
        dict(LOCAL, endpoint="http://127.0.0.1:11434/v1/chat/completions"),
        dict(LOCAL, endpoint="http://127.0.0.1:11434/v1//"),
        dict(LOCAL, endpoint="http://127.0.0.1:11434/v1?x=1"),
        dict(LOCAL, endpoint="http://user@127.0.0.1:11434/v1"),
        dict(LOCAL, endpoint="http://127.0.0.1:11434/v1\n"),
        dict(LOCAL, endpoint=" http://127.0.0.1:11434/v1"),
        dict(LOCAL, endpoint=11434),
        dict(LOCAL, endpoint=None),
        # Local model ids.
        dict(LOCAL, model=""),
        dict(LOCAL, model="-qwen"),
        dict(LOCAL, model="/qwen"),
        dict(LOCAL, model="qwen 3"),
        dict(LOCAL, model="qwen\n"),
        dict(LOCAL, model="qwen@latest"),
        dict(LOCAL, model="a" * 129),
        dict(LOCAL, model=["qwen"]),
        dict(LOCAL, model=None),
    ],
)
def test_config_rejects(tmp_path, body):
    with pytest.raises(ValueError) as error:
        load(tmp_path, body)
    # Errors never echo configured values back.
    assert "127.0.0.1" not in str(error.value) and "qwen" not in str(error.value)


def test_config_file_rules(tmp_path):
    assert isolation.extractor_config(tmp_path / "missing.json") is None
    for mode in (0o644, 0o640, 0o604, 0o660):
        with pytest.raises(ValueError, match="owner-only"):
            load(tmp_path, LOCAL, mode)
    with pytest.raises(ValueError, match="owner-only"):
        load(tmp_path, None, raw=json.dumps(dict(LOCAL, model="q")) + " " * 4096)
    (tmp_path / "real.json").write_text(json.dumps(LOCAL))
    os.chmod(tmp_path / "real.json", 0o600)
    link = tmp_path / "link.json"
    link.symlink_to(tmp_path / "real.json")
    with pytest.raises(ValueError, match="owner-only"):
        isolation.extractor_config(link)
    with pytest.raises(ValueError):
        load(tmp_path, None, raw="{not json")


def test_env_bedrock_is_unchanged_plus_provider(tmp_path):
    home = tmp_path / "home"
    env = isolation.extractor_env(BEDROCK, home)
    assert env == {
        "MM_EXTRACTOR_PROVIDER": "bedrock",
        "HOME": str(home),
        "AWS_CONFIG_FILE": str(home / ".aws" / "config"),
        "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
        "AWS_PROFILE": "moneymotion-extractor",
        "AWS_EC2_METADATA_DISABLED": "true",
        "MM_EXTRACTOR_URL": URL,
        "MM_EXTRACTOR_REGION": "us-east-1",
    }
    model = isolation.extractor_env(dict(BEDROCK, model="openai.gpt-6-3-astra"), home)
    assert model == dict(env, MM_EXTRACTOR_MODEL="openai.gpt-6-3-astra")


def test_env_local_has_no_home_or_aws(tmp_path):
    env = isolation.extractor_env(LOCAL, tmp_path / "home")
    assert env == {
        "MM_EXTRACTOR_PROVIDER": "local",
        "MM_EXTRACTOR_ENDPOINT": "http://127.0.0.1:11434/v1",
        "MM_EXTRACTOR_MODEL": "qwen3:32b",
    }


def test_policy_is_chosen_by_provider(tmp_path):
    python, home = Path(sys.executable), tmp_path / "home"
    bedrock = isolation.extractor_policy(tmp_path, python, BEDROCK, home)
    assert bedrock == isolation.extractor_profile(tmp_path, python, home / ".aws")
    local = isolation.extractor_policy(tmp_path, python, LOCAL, home)
    assert local == isolation.local_extractor_profile(tmp_path, python, 11434)
    assert '(remote ip "localhost:11434")' in local
    for absent in (".aws", "443", "mDNSResponder", "file-write* (subpath", "/etc/ssl"):
        assert absent not in local
    base = isolation.profile(
        [tmp_path / "extractor.py", tmp_path / "parser.py", python.parent.parent]
    )
    assert local.startswith(base)
    extra = [line.strip() for line in local[len(base) :].splitlines() if line.strip()]
    assert extra == ['(allow network-outbound (remote ip "localhost:11434"))']


PROBE = """
import json, socket, sys, urllib.request
home, data, port, closed = sys.argv[1:5]
def denied(fn):
    try:
        fn()
    except PermissionError:
        return True
    return False
def connect(host, p):
    socket.create_connection((host, int(p)), timeout=3).close()
assert denied(lambda: open(home + '/.aws/config').read()), 'aws readable'
assert denied(lambda: open(data + '/ledger.db').read()), 'ledger readable'
assert denied(lambda: open(home + '/new.txt', 'w')), 'home writable'
assert denied(lambda: connect('127.0.0.1', closed)), 'other loopback port open'
assert denied(lambda: connect('1.1.1.1', 443)), 'outbound 443 open'
assert denied(lambda: connect('8.8.8.8', 53)), 'outbound 53 open'
connect('127.0.0.1', port)
request = urllib.request.Request(
    'http://127.0.0.1:' + port + '/v1/chat/completions',
    data=b'{}', headers={'content-type': 'application/json'})
with urllib.request.urlopen(request, timeout=5) as response:
    assert json.load(response) == {'ok': True}
print('sandbox-ok')
"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@macos
def test_local_sandbox_reaches_only_the_configured_loopback_port(tmp_path):
    release, home, data = tmp_path / "release", tmp_path / "home", tmp_path / "data"
    for d in (release, home / ".aws", data):
        d.mkdir(parents=True)
    for name in ("extractor.py", "parser.py"):
        (release / name).write_bytes((ROOT / name).read_bytes())
    (home / ".aws" / "config").write_text("[profile mm]\n")
    (data / "ledger.db").write_text("ledger")
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    config = {
        "provider": "local",
        "endpoint": f"http://127.0.0.1:{port}/v1",
        "model": "m",
    }
    policy = isolation.extractor_policy(release, Path(sys.executable), config, home)
    try:
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen(1)
            p = subprocess.run(
                [
                    "/usr/bin/sandbox-exec", "-p", policy, sys.executable, "-I", "-B",
                    "-c", PROBE, str(home), str(data), str(port),
                    str(other.getsockname()[1]),
                ],
                env=isolation.extractor_env(config, home),
                cwd="/",
                capture_output=True,
                text=True,
                timeout=60,
            )  # fmt: skip
    finally:
        server.shutdown()
        server.server_close()
    assert p.returncode == 0, p.stderr[-2000:]
    assert p.stdout.strip() == "sandbox-ok"


@macos
def test_local_sandbox_denies_the_same_port_without_the_rule(tmp_path):
    # Control: the base profile alone blocks the listener, so the rule is what opens it.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        base = isolation.profile([Path(sys.executable).parent.parent])
        code = (
            "import socket,sys\n"
            "try: socket.create_connection(('127.0.0.1',int(sys.argv[1])),timeout=3)\n"
            "except PermissionError: sys.exit(0)\n"
            "sys.exit(1)\n"
        )
        p = subprocess.run(
            ["/usr/bin/sandbox-exec", "-p", base, sys.executable, "-I", "-B", "-c",
             code, str(port)],
            env={},
            timeout=60,
        )  # fmt: skip
    assert p.returncode == 0
