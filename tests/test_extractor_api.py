"""API side of model-agnostic AI extraction: problem codes, dev config and conversion.

Synthetic statements only (built by the test_statements helpers).
"""

import base64
import json
import subprocess

import pytest
from test_statements import pdf

import api

ENDPOINT = "http://127.0.0.1:11434/v1"
ACCOUNT = "123456789012"
DEV_ENV = (
    "MM_INSTALLED",
    "MM_EXTRACTOR_FD",
    "MM_EXTRACTOR_PROVIDER",
    "MM_EXTRACTOR_URL",
    "MM_EXTRACTOR_REGION",
    "MM_EXTRACTOR_ENDPOINT",
    "MM_EXTRACTOR_MODEL",
    "AWS_PROFILE",
)
# Exactly the Lambda response shape, which the local provider returns too.
LOCAL_RESULT = {
    "version": 1,
    "status": "ok",
    "currency": "USD",
    "rows": [
        ["2026-06-01", "Corner bakery", "-4.50"],
        ["2026-06-03", "Example payroll", "20.00"],
    ],
    "opening_balance": "50.00",
    "closing_balance": "65.50",
    "reconciled": True,
}


def unusual_pdf():
    # Two amounts per line without a header: the local PDF reader rejects the layout.
    return pdf(
        [
            "Example Bank   Account " + ACCOUNT,
            "06/01   Corner bakery           4.50        45.50",
            "06/03   Example payroll        20.00        65.50",
        ]
    )


@pytest.fixture
def clean_env(monkeypatch):
    for name in DEV_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(api, "demo", False)
    return monkeypatch


def convert_with(monkeypatch, result):
    sent = []

    def remote(text, hints):
        sent.append((text, hints))
        return result

    monkeypatch.setattr(api, "remote_extract", remote)
    out = api.convert(base64.b64encode(unusual_pdf()).decode(), {"year": "2026"})
    return out, sent


@pytest.mark.parametrize(
    ("code", "problem"),
    [
        ("local_unavailable", "aiLocal"),
        ("model_not_allowed", "aiConfig"),
        ("config", "aiConfig"),
        ("credentials", "aiLogin"),
        ("unredacted_numbers", "aiMask"),
        ("model_truncated", "aiFailed"),
        ("invalid_model_output", "aiFailed"),
        ("unavailable", "aiFailed"),
    ],
)
def test_error_codes_map_to_problems(monkeypatch, code, problem):
    out, _ = convert_with(monkeypatch, {"version": 1, "error": code})
    assert out == {"problem": problem}


def test_problems_the_ui_knows():
    source = (api.l.ROOT / "web/app.tsx").read_text("utf-8")
    for problem in set(api.AI_PROBLEMS.values()) | {"aiFailed"}:
        assert f"\n  {problem}:" in source


def test_dev_local_provider_enables_extraction(clean_env):
    assert not api.extractor_enabled()
    clean_env.setenv("MM_EXTRACTOR_PROVIDER", "local")
    assert not api.extractor_enabled()
    clean_env.setenv("MM_EXTRACTOR_ENDPOINT", ENDPOINT)
    clean_env.setenv("MM_EXTRACTOR_MODEL", "example-model")
    assert api.extractor_enabled()
    clean_env.setattr(api, "demo", True)
    assert not api.extractor_enabled()


def test_dev_bedrock_still_needs_url(clean_env):
    clean_env.setenv("MM_EXTRACTOR_ENDPOINT", ENDPOINT)
    assert not api.extractor_enabled()
    clean_env.setenv("MM_EXTRACTOR_PROVIDER", "bedrock")
    assert not api.extractor_enabled()
    clean_env.setenv(
        "MM_EXTRACTOR_URL",
        "https://abcdefghijklmnopqrstuvwxyz012345.lambda-url.us-east-1.on.aws/",
    )
    assert api.extractor_enabled()


def test_installed_path_ignores_dev_variables(clean_env):
    clean_env.setenv("MM_INSTALLED", "1")
    clean_env.setenv("MM_EXTRACTOR_PROVIDER", "local")
    clean_env.setenv("MM_EXTRACTOR_ENDPOINT", ENDPOINT)
    assert not api.extractor_enabled()
    clean_env.setenv("MM_EXTRACTOR_FD", "9")
    assert api.extractor_enabled()


def captured_child_env(monkeypatch):
    seen = {}

    def run(args, **kw):
        seen.update(kw["env"])
        return subprocess.CompletedProcess(args, 0, json.dumps(LOCAL_RESULT))

    monkeypatch.setattr(api.subprocess, "run", run)
    assert api.remote_extract("masked", {}) == LOCAL_RESULT
    return seen


def test_dev_local_child_gets_no_aws_or_home(clean_env):
    clean_env.setenv("HOME", "/nonexistent-home")
    clean_env.setenv("AWS_PROFILE", "mm")
    clean_env.setenv("MM_EXTRACTOR_PROVIDER", "local")
    clean_env.setenv("MM_EXTRACTOR_ENDPOINT", ENDPOINT)
    clean_env.setenv("MM_EXTRACTOR_MODEL", "example-model")
    assert captured_child_env(clean_env) == {
        "MM_EXTRACTOR_PROVIDER": "local",
        "MM_EXTRACTOR_ENDPOINT": ENDPOINT,
        "MM_EXTRACTOR_MODEL": "example-model",
    }


def test_dev_bedrock_child_gets_model_but_no_endpoint(clean_env):
    clean_env.setenv("HOME", "/nonexistent-home")
    clean_env.setenv("MM_EXTRACTOR_URL", "https://example.invalid/")
    clean_env.setenv("MM_EXTRACTOR_MODEL", "anthropic.claude-example")
    clean_env.setenv("MM_EXTRACTOR_ENDPOINT", ENDPOINT)
    env = captured_child_env(clean_env)
    assert env["MM_EXTRACTOR_MODEL"] == "anthropic.claude-example"
    assert "MM_EXTRACTOR_ENDPOINT" not in env and env["HOME"] == "/nonexistent-home"


def test_convert_accepts_a_local_provider_result(monkeypatch):
    out, sent = convert_with(monkeypatch, LOCAL_RESULT)
    ((text, hints),) = sent
    assert ACCOUNT not in text and hints == {"year": "2026"}
    assert out["rows"] == 2 and out["reconciled"] is True
    data = api.parse_file(out["file"], {}, {})
    assert data["currency"] == "USD"
    assert [r[:3] for r in data["rows"]] == [
        ["2026-06-01", "Corner bakery", -450],
        ["2026-06-03", "Example payroll", 2000],
    ]
    assert data["info"]["opening"] == 5000 and data["info"]["closing"] == 6550
