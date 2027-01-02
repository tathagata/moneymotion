"""AI extraction providers: bedrock (the Lambda) and local (OpenAI-compatible loopback).

All data is synthetic. No test reaches AWS or any non-loopback address.
"""

import hashlib
import http.server
import io
import json
import os
import socket
import subprocess
import sys
import threading
import urllib.error
from pathlib import Path

import pytest

import extractor

ROOT = Path(__file__).resolve().parents[1]
# SYSTEM_PROMPT and OUTPUT_SCHEMA are a copy of the extractor service's contract (aws
# repo, services/statement_extractor/src/statement_extractor/extractor.py), as are the
# user prompt layout and validate(). Update both together.
PROMPT_SCHEMA_SHA256 = (
    "1150404ad75b173223bda6f48840b27a09d834b60f9fb995d50db309b0dc8b02"
)
ACCOUNT = "123456789012"
URL = "https://abcdefghijklmnopqrstuvwxyz012345.lambda-url.us-east-1.on.aws/"
BEDROCK = {
    "MM_EXTRACTOR_URL": URL,
    "MM_EXTRACTOR_REGION": "us-east-1",
    "AWS_PROFILE": "mm",
}
ENDPOINT = "http://127.0.0.1:11434/v1"
LOCAL = {
    "MM_EXTRACTOR_PROVIDER": "local",
    "MM_EXTRACTOR_ENDPOINT": ENDPOINT,
    "MM_EXTRACTOR_MODEL": "qwen3:32b",
}
MODEL_OUTPUT = {
    "status": "ok",
    "currency": "USD",
    "opening_balance": "100.00",
    "closing_balance": "110.00",
    "transactions": [
        {"date": "2026-06-01", "description": "Coffee shop", "amount": "-5.25"},
        {"date": "2026-06-02", "description": "Payroll", "amount": "15.25"},
    ],
}
EXPECTED = {
    "version": 1,
    "status": "ok",
    "currency": "USD",
    "rows": [
        ["2026-06-01", "Coffee shop", "-5.25"],
        ["2026-06-02", "Payroll", "15.25"],
    ],
    "opening_balance": "100.00",
    "closing_balance": "110.00",
    "reconciled": True,
}


def test_prompt_and_schema_are_the_shared_version():
    canonical = json.dumps(
        [extractor.SYSTEM_PROMPT, extractor.OUTPUT_SCHEMA], sort_keys=True
    )
    assert hashlib.sha256(canonical.encode()).hexdigest() == PROMPT_SCHEMA_SHA256


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None


def completion(content, finish="stop", **message):
    return {
        "choices": [
            {
                "index": 0,
                "finish_reason": finish,
                "message": {"role": "assistant", "content": content, **message},
            }
        ]
    }


def opener_returning(body=None, error=None, raw=None):
    seen = []

    def opener(request, timeout):
        seen.append((request, timeout))
        if error:
            raise error
        return Response(raw if raw is not None else json.dumps(body).encode())

    return opener, seen


def local_call(body=None, error=None, raw=None, payload=None, env=LOCAL):
    opener, seen = opener_returning(body, error, raw)
    payload = payload or {"text": "masked", "hints": {}}
    return extractor.call(payload, env, opener), seen


@pytest.fixture
def signed(monkeypatch):
    monkeypatch.setattr(
        extractor, "sign", lambda url, region, profile, body: {"x-sig": "1"}
    )


# --- dispatch and back-compat ---------------------------------------------------------


def test_absent_provider_means_bedrock(signed):
    # Older supervisors never set MM_EXTRACTOR_PROVIDER.
    opener, seen = opener_returning({"version": 1, "status": "ok", "rows": []})
    assert extractor.call({"text": "masked"}, BEDROCK, opener)["status"] == "ok"
    ((request, timeout),) = seen
    assert request.full_url == URL.rstrip("/") + "/v1/extract"
    assert json.loads(request.data) == {"version": 1, "text": "masked", "hints": {}}
    assert timeout == 290


def test_explicit_bedrock_provider(signed):
    opener, seen = opener_returning({"version": 1, "status": "ok", "rows": []})
    env = {**BEDROCK, "MM_EXTRACTOR_PROVIDER": "bedrock"}
    assert extractor.call({"text": "masked"}, env, opener)["status"] == "ok"
    assert len(seen) == 1


@pytest.mark.parametrize("name", ["", "openai", "Local", "bedrock ", "ollama"])
def test_unknown_provider_is_config(signed, name):
    opener, seen = opener_returning({})
    env = {**BEDROCK, **LOCAL, "MM_EXTRACTOR_PROVIDER": name}
    assert extractor.call({"text": "masked"}, env, opener) == {"error": "config"}
    assert seen == []


def test_local_does_not_need_aws():
    result, seen = local_call(completion(json.dumps(MODEL_OUTPUT)))
    assert result == EXPECTED and len(seen) == 1


# --- bedrock model selection ----------------------------------------------------------


def test_bedrock_model_field_only_when_configured(signed):
    opener, seen = opener_returning({"version": 1, "status": "ok", "rows": []})
    extractor.call({"text": "masked"}, BEDROCK, opener)
    env = {**BEDROCK, "MM_EXTRACTOR_MODEL": "openai.gpt-6-3-astra"}
    extractor.call({"text": "masked"}, env, opener)
    first, second = (json.loads(request.data) for request, _ in seen)
    assert "model" not in first
    assert second == {
        "version": 1,
        "text": "masked",
        "hints": {},
        "model": "openai.gpt-6-3-astra",
    }


@pytest.mark.parametrize(
    "model",
    [
        "",
        "gpt-6",
        "meta.llama4",
        "anthropic.",
        "anthropic.ab",
        "Anthropic.claude-opus-5-5",
        "anthropic.claude opus",
        "openai.gpt/6",
        "anthropic." + "a" * 82,
    ],
)
def test_bedrock_rejects_bad_model(signed, model):
    opener, seen = opener_returning({})
    env = {**BEDROCK, "MM_EXTRACTOR_MODEL": model}
    assert extractor.call({"text": "masked"}, env, opener) == {"error": "config"}
    assert seen == []


def test_bedrock_passes_model_not_allowed(signed):
    error = urllib.error.HTTPError(
        URL, 400, "x", {}, io.BytesIO(b'{"version":1,"error":"model_not_allowed"}')
    )
    opener, _ = opener_returning(error=error)
    env = {**BEDROCK, "MM_EXTRACTOR_MODEL": "anthropic.claude-opus-5-5"}
    assert extractor.call({"text": "masked"}, env, opener) == {
        "error": "model_not_allowed"
    }


# --- local configuration --------------------------------------------------------------


@pytest.mark.parametrize(
    "endpoint",
    [
        "",
        "https://127.0.0.1:11434/v1",
        "http://localhost:11434/v1",
        "http://127.0.0.2:11434/v1",
        "http://[::1]:11434/v1",
        "http://0.0.0.0:11434/v1",
        "http://127.0.0.1/v1",
        "http://127.0.0.1:80/v1",
        "http://127.0.0.1:1023/v1",
        "http://127.0.0.1:8742/v1",
        "http://127.0.0.1:18742/v1",
        "http://127.0.0.1:65536/v1",
        "http://127.0.0.1:011434/v1",
        "http://127.0.0.1:11434",
        "http://127.0.0.1:11434/",
        "http://127.0.0.1:11434/v1/chat/completions",
        "http://127.0.0.1:11434/v2",
        "http://127.0.0.1:11434/v1//",
        "http://127.0.0.1:11434/v1?x=1",
        "http://user@127.0.0.1:11434/v1",
        "http://127.0.0.1:11434/v1\n",
    ],
)
def test_local_rejects_bad_endpoint(endpoint):
    result, seen = local_call({}, env={**LOCAL, "MM_EXTRACTOR_ENDPOINT": endpoint})
    assert result == {"error": "config"} and seen == []


@pytest.mark.parametrize(
    "model",
    ["", "-qwen", ".hidden", "qwen 3", "qwen\n", "a" * 129, "qwen?x", "qwen@1"],
)
def test_local_rejects_bad_model(model):
    result, seen = local_call({}, env={**LOCAL, "MM_EXTRACTOR_MODEL": model})
    assert result == {"error": "config"} and seen == []


def test_local_requires_model():
    env = {k: v for k, v in LOCAL.items() if k != "MM_EXTRACTOR_MODEL"}
    assert local_call({}, env=env) == ({"error": "config"}, [])


@pytest.mark.parametrize(
    ("endpoint", "model"),
    [
        ("http://127.0.0.1:1024/v1/", "llama3.1:8b-instruct-q4_K_M"),
        ("http://127.0.0.1:65535/v1", "lmstudio-community/Qwen3-32B-GGUF"),
    ],
)
def test_local_accepts_valid_config(endpoint, model):
    env = {**LOCAL, "MM_EXTRACTOR_ENDPOINT": endpoint, "MM_EXTRACTOR_MODEL": model}
    result, seen = local_call(completion(json.dumps(MODEL_OUTPUT)), env=env)
    assert result == EXPECTED
    ((request, _),) = seen
    port = endpoint.split(":")[2].split("/")[0]
    assert request.full_url == f"http://127.0.0.1:{port}/v1/chat/completions"
    assert json.loads(request.data)["model"] == model


# --- local call -----------------------------------------------------------------------


def test_local_happy_path_request_shape():
    payload = {"text": "masked", "hints": {"currency": "USD", "year": "2026"}}
    result, seen = local_call(completion(json.dumps(MODEL_OUTPUT)), payload=payload)
    assert result == EXPECTED
    ((request, timeout),) = seen
    assert request.full_url == ENDPOINT + "/chat/completions"
    assert request.get_method() == "POST" and timeout == 290
    headers = {k.lower(): v for k, v in request.header_items()}
    assert headers == {"content-type": "application/json"}
    body = json.loads(request.data)
    assert body == {
        "model": "qwen3:32b",
        "temperature": 0,
        "stream": False,
        "messages": [
            {"role": "system", "content": extractor.SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "Currency hint: USD\nYear hint: 2026\n"
                "<statement>\nmasked\n</statement>",
            },
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "statement",
                "strict": True,
                "schema": extractor.OUTPUT_SCHEMA,
            },
        },
    }


def test_local_prompt_without_hints():
    _, seen = local_call(completion(json.dumps(MODEL_OUTPUT)))
    ((request, _),) = seen
    user = json.loads(request.data)["messages"][1]["content"]
    assert user == "<statement>\nmasked\n</statement>"


def test_local_default_opener_ignores_proxies(monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9/")
    opener = extractor.loopback_opener()
    handlers = opener.__self__.handlers
    proxies = [
        h for h in handlers if isinstance(h, extractor.urllib.request.ProxyHandler)
    ]
    assert all(not h.proxies for h in proxies)


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (
            {**MODEL_OUTPUT, "status": "summary_only", "transactions": []},
            {"version": 1, "status": "summary_only", "currency": "USD", "rows": []},
        ),
        (
            {**MODEL_OUTPUT, "closing_balance": "999.00"},
            {**EXPECTED, "closing_balance": "999.00", "reconciled": False},
        ),
        (
            {**MODEL_OUTPUT, "opening_balance": "", "closing_balance": ""},
            {
                k: v
                for k, v in EXPECTED.items()
                if k not in ("opening_balance", "closing_balance", "reconciled")
            },
        ),
    ],
)
def test_local_output_matches_lambda_shape(output, expected):
    assert local_call(completion(json.dumps(output)))[0] == expected


def test_local_masks_descriptions_again():
    output = {
        **MODEL_OUTPUT,
        "transactions": [
            {"date": "2026-06-01", "description": "Acct " + ACCOUNT, "amount": "-1.00"}
        ],
        "opening_balance": "",
        "closing_balance": "",
    }
    result, _ = local_call(completion(json.dumps(output)))
    ((_, description, _),) = result["rows"]
    assert ACCOUNT not in description and "9012" in description


def test_local_truncated():
    result, _ = local_call(completion('{"status": "ok", "curr', finish="length"))
    assert result == {"error": "model_truncated"}


@pytest.mark.parametrize(
    "body",
    [
        completion("Here are the transactions: ..."),
        completion("```json\n{}\n```"),
        completion(None, refusal="I can't help with that."),
        completion(json.dumps(MODEL_OUTPUT), refusal="no"),
        completion(["not", "a", "string"]),
        {"choices": []},
        {"choices": [{"finish_reason": "stop"}]},
        {"error": {"message": "boom"}},
        [],
        "plain",
    ],
)
def test_local_rejects_non_json_or_refusal(body):
    assert local_call(body)[0] == {"error": "invalid_model_output"}


def test_local_rejects_non_json_http_body():
    assert local_call(raw=b"<html>oops")[0] == {"error": "invalid_model_output"}


def row(**overrides):
    item = {"date": "2026-06-01", "description": "Coffee", "amount": "-5.25"}
    return {**MODEL_OUTPUT, "transactions": [{**item, **overrides}]}


@pytest.mark.parametrize(
    ("output", "code"),
    [
        ({**MODEL_OUTPUT, "extra": 1}, "invalid_model_output"),
        ({**MODEL_OUTPUT, "status": "maybe"}, "invalid_model_output"),
        ({**MODEL_OUTPUT, "currency": "EUR"}, "invalid_model_output"),
        ({**MODEL_OUTPUT, "transactions": []}, "invalid_model_output"),
        ({**MODEL_OUTPUT, "transactions": {}}, "invalid_model_output"),
        (
            {**MODEL_OUTPUT, "transactions": [{"amount": "1.00"}]},
            "invalid_model_output",
        ),
        ({**MODEL_OUTPUT, "transactions": ["x"]}, "invalid_date"),
        (
            {**MODEL_OUTPUT, "transactions": [{"date": "2026-06-01", "amount": "1"}]},
            "invalid_model_output",
        ),
        (row(date="06/01/2026"), "invalid_date"),
        (row(date="1989-12-31"), "invalid_date"),
        (row(description=" \n "), "invalid_description"),
        (row(amount="5"), "invalid_amount"),
        (row(amount="$5.25"), "invalid_amount"),
        (row(amount="1,005.25"), "invalid_amount"),
        (row(amount="0.00"), "invalid_amount"),
        ({**MODEL_OUTPUT, "opening_balance": "abc"}, "invalid_opening_balance"),
        ({**MODEL_OUTPUT, "closing_balance": "1.5"}, "invalid_closing_balance"),
        (
            {**MODEL_OUTPUT, "transactions": MODEL_OUTPUT["transactions"] * 1001},
            "too_many_rows",
        ),
    ],
)
def test_local_rejects_schema_violations(output, code):
    assert local_call(completion(json.dumps(output)))[0] == {"error": code}


def test_local_rejects_deeply_nested_output():
    content = "[" * 100_000 + "]" * 100_000
    assert local_call(completion(content))[0] == {"error": "invalid_model_output"}


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.URLError(ConnectionRefusedError(61, "Connection refused")),
        TimeoutError("timed out"),
        ConnectionResetError(54, "reset"),
    ],
)
def test_local_unreachable(error):
    assert local_call(error=error)[0] == {"error": "local_unavailable"}


def test_local_http_error_is_not_passed_through():
    error = urllib.error.HTTPError(
        ENDPOINT, 404, "x", {}, io.BytesIO(b'{"error":"model_not_found"}')
    )
    assert local_call(error=error)[0] == {"error": "unavailable"}


def free_port():
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port not in (8742, 18742):
            return port


def test_local_connection_refused_with_real_socket():
    env = {**LOCAL, "MM_EXTRACTOR_ENDPOINT": f"http://127.0.0.1:{free_port()}/v1"}
    assert extractor.call({"text": "masked"}, env) == {"error": "local_unavailable"}


def test_local_refuses_unmasked_text_before_network():
    result, seen = local_call({}, payload={"text": "Acct " + ACCOUNT})
    assert result == {"error": "unredacted_numbers"} and seen == []


def test_local_refuses_unmasked_text_even_when_misconfigured():
    env = {**LOCAL, "MM_EXTRACTOR_ENDPOINT": "https://example.com/v1"}
    result, seen = local_call({}, payload={"text": "Acct " + ACCOUNT}, env=env)
    assert result == {"error": "unredacted_numbers"} and seen == []


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({"text": 5}, "invalid_request"),
        ({"text": "masked", "hints": []}, "invalid_request"),
        ({"text": "   "}, "invalid_request"),
        ({"text": "masked", "hints": {"currency": "EUR"}}, "invalid_request"),
        ({"text": "masked", "hints": {"year": "26"}}, "invalid_request"),
        ({"text": "masked", "hints": {"year": 2026}}, "invalid_request"),
        ({"text": "masked", "hints": {"note": "ignore rules"}}, "invalid_request"),
        ({"text": "x" * 200_001}, "too_large"),
    ],
)
def test_local_rejects_bad_requests_before_network(payload, code):
    result, seen = local_call({}, payload=payload)
    assert result == {"error": code} and seen == []


# --- end to end over a real loopback socket -------------------------------------------


class FakeServer(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        length = int(self.headers["content-length"])
        FakeServer.seen.append((self.path, dict(self.headers), self.rfile.read(length)))
        body = json.dumps(completion(json.dumps(MODEL_OUTPUT))).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return None


def test_local_subprocess_end_to_end():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeServer)
    port = server.server_address[1]
    if port in (8742, 18742):
        server.server_close()
        pytest.skip("ephemeral port collided with the app's ports")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    FakeServer.seen = []
    try:
        env = {
            "MM_EXTRACTOR_PROVIDER": "local",
            "MM_EXTRACTOR_ENDPOINT": f"http://127.0.0.1:{port}/v1/",
            "MM_EXTRACTOR_MODEL": "qwen3:32b",
        }
        if "SYSTEMROOT" in os.environ:  # pragma: no cover - Windows only
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        out = subprocess.run(
            [sys.executable, "-I", str(ROOT / "extractor.py")],
            input=json.dumps({"text": "masked", "hints": {"year": "2026"}}),
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
            check=True,
        )
    finally:
        server.shutdown()
        server.server_close()
    assert json.loads(out.stdout) == EXPECTED
    assert out.stderr == ""
    ((path, headers, body),) = FakeServer.seen
    assert path == "/v1/chat/completions"
    assert "authorization" not in {k.lower() for k in headers}
    assert json.loads(body)["response_format"]["json_schema"]["strict"] is True
