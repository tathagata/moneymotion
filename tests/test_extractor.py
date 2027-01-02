"""Optional AI extraction: masking, text mode, the network client and the API converter.

All data is synthetic. No test reaches AWS.
"""

import base64
import csv
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest
from test_statements import pdf, xlsx

import api
import extractor
import isolation
from parser import ImportProblem, mask, statement_text, unmasked_count

ROOT = Path(__file__).resolve().parents[1]
VECTORS = json.loads(
    (ROOT / "tests/fixtures/redaction-vectors.json").read_text("utf-8")
)
# Same file as the extractor service's contract (aws repo,
# services/statement_extractor/contract/redaction-vectors.json). Update both together.
VECTORS_SHA256 = "49408dd48f9281269cc0d7158eb1e5d9cf8682b89541b8e73a0d2be46f065997"
CARD = "4111 1111 1111 1111"
ACCOUNT = "123456789012"
URL = "https://abcdefghijklmnopqrstuvwxyz012345.lambda-url.us-east-1.on.aws/"
ENV = {"MM_EXTRACTOR_URL": URL, "MM_EXTRACTOR_REGION": "us-east-1", "AWS_PROFILE": "mm"}


def test_contract_file_is_the_shared_version():
    digest = hashlib.sha256(
        (ROOT / "tests/fixtures/redaction-vectors.json").read_bytes()
    )
    assert digest.hexdigest() == VECTORS_SHA256


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda c: c["name"])
def test_masking_matches_service_contract(case):
    assert mask(case["input"]) == case["masked"]
    assert unmasked_count(case["input"]) == case["unmasked"]


def unusual_pdf():
    # Two amounts per line without a header: the local PDF reader rejects the layout.
    return pdf(
        [
            "Example Bank   Account " + ACCOUNT,
            "Card " + CARD,
            "06/01   Coffee shop            5.25        94.75",
            "06/02   Payroll              15.25        110.00",
        ]
    )


def test_text_mode_masks_numbers_and_keeps_columns():
    text = statement_text(unusual_pdf(), {})["text"]
    assert ACCOUNT not in text and "1111 1111 1111 1111" not in text
    assert "••••••••9012" in text
    assert "Coffee shop            5.25" in text
    assert unmasked_count(text) == 0


def test_text_mode_reads_spreadsheets_and_sheet_choice():
    book = xlsx(["Date", "Memo", "Amt"], ["2026-06-01", "Transfer " + ACCOUNT, -5.25])
    assert "Transfer ••••••••9012\t-5.25" in (statement_text(book, {})["text"])
    multi = xlsx(["a"], multi=True)
    assert statement_text(multi, {}) == {"sheets": ["Instructions", "Transactions"]}


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"date,description,amount\n2026-06-01,x,1.00\n", "layout"),
        (pdf([]), "scan"),
        (b"", "size"),
    ],
)
def test_text_mode_refuses(raw, code):
    with pytest.raises(ImportProblem, match=code):
        statement_text(raw, {})


def test_parser_entrypoint_text_mode():
    request = dict(
        file=base64.b64encode(unusual_pdf()).decode(), mapping={}, mode="text"
    )
    out = subprocess.run(
        [sys.executable, "-I", str(ROOT / "parser.py")],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        env={},
        check=True,
    )
    assert "•" in json.loads(out.stdout)["text"]


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None


def opener_returning(body=None, error=None):
    seen = []

    def opener(request, timeout):
        seen.append(request)
        if error:
            raise error
        return Response(json.dumps(body).encode())

    return opener, seen


@pytest.fixture
def signed(monkeypatch):
    monkeypatch.setattr(
        extractor, "sign", lambda url, region, profile, body: {"x-sig": "1"}
    )


def test_client_posts_masked_text(signed):
    opener, seen = opener_returning({"version": 1, "status": "ok", "rows": []})
    result = extractor.call(
        {"text": "masked", "hints": {"currency": "USD"}}, ENV, opener
    )
    assert result["status"] == "ok"
    (request,) = seen
    assert request.full_url == URL.rstrip("/") + "/v1/extract"
    assert json.loads(request.data) == {
        "version": 1,
        "text": "masked",
        "hints": {"currency": "USD"},
    }


def test_client_refuses_unmasked_text_before_network(signed):
    opener, seen = opener_returning({})
    assert extractor.call({"text": "Acct " + ACCOUNT}, ENV, opener) == {
        "error": "unredacted_numbers"
    }
    assert seen == []


@pytest.mark.parametrize(
    ("env", "code"),
    [
        ({**ENV, "MM_EXTRACTOR_URL": "https://evil.example.com/"}, "config"),
        ({**ENV, "MM_EXTRACTOR_REGION": "us-west-2"}, "config"),
        ({**ENV, "AWS_PROFILE": "a b"}, "config"),
    ],
)
def test_client_rejects_bad_config(signed, env, code):
    opener, seen = opener_returning({})
    assert extractor.call({"text": "masked"}, env, opener) == {"error": code}
    assert seen == []


def http_error(status, body):
    return urllib.error.HTTPError(URL, status, "x", {}, io.BytesIO(body))


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (
            http_error(503, b'{"version":1,"error":"retention_not_zero"}'),
            "retention_not_zero",
        ),
        (http_error(403, b"{}"), "credentials"),
        (http_error(500, b"<html>Internal"), "unavailable"),
        (http_error(422, b'{"error":"<script>"}'), "unavailable"),
        (urllib.error.URLError("dns"), "unavailable"),
    ],
)
def test_client_maps_errors_to_safe_codes(signed, error, code):
    opener, _ = opener_returning(error=error)
    assert extractor.call({"text": "masked"}, ENV, opener) == {"error": code}


def test_client_reports_expired_sso(monkeypatch):
    def expired(*_):
        raise RuntimeError("Token has expired")

    monkeypatch.setattr(extractor, "sign", expired)
    opener, seen = opener_returning({})
    assert extractor.call({"text": "masked"}, ENV, opener) == {"error": "credentials"}
    assert seen == []


def test_sigv4_uses_lambda_service(monkeypatch, tmp_path):
    config = tmp_path / "config"
    config.write_text("[profile mm]\nregion = us-east-1\n")
    credentials = tmp_path / "credentials"
    credentials.write_text(
        "[mm]\naws_access_key_id = AKIDEXAMPLE\naws_secret_access_key = fake\n"
    )
    monkeypatch.setenv("AWS_CONFIG_FILE", str(config))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(credentials))
    headers = extractor.sign(URL, "us-east-1", "mm", b"{}")
    assert "/us-east-1/lambda/aws4_request" in headers["Authorization"]


GOOD = {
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


def convert_with(monkeypatch, result):
    sent = []

    def remote(text, hints):
        sent.append((text, hints))
        return result

    monkeypatch.setattr(api, "remote_extract", remote)
    out = api.convert(base64.b64encode(unusual_pdf()).decode(), {"year": "2026"})
    return out, sent


def test_convert_returns_csv_that_the_normal_reader_accepts(monkeypatch):
    out, sent = convert_with(monkeypatch, GOOD)
    ((text, hints),) = sent
    assert ACCOUNT not in text and hints == {"year": "2026"}
    assert out["rows"] == 2 and out["reconciled"] is True
    data = api.parse_file(out["file"], {}, {})
    assert data["currency"] == "USD"
    assert [r[:3] for r in data["rows"]] == [
        ["2026-06-01", "Coffee shop", -525],
        ["2026-06-02", "Payroll", 1525],
    ]
    assert data["info"]["opening"] == 10000 and data["info"]["closing"] == 11000


def test_convert_escapes_descriptions_as_data(monkeypatch):
    tricky = dict(
        GOOD, rows=[["2026-06-01", '=HYPERLINK("x"),"quoted"\nline', "-1.00"]]
    )
    out, _ = convert_with(monkeypatch, tricky)
    rows = list(csv.reader(io.StringIO(base64.b64decode(out["file"]).decode())))
    assert rows[1][1] == '=HYPERLINK("x"),"quoted"\nline' and len(rows) == 2


@pytest.mark.parametrize(
    ("result", "problem"),
    [
        ({"error": "credentials"}, "aiLogin"),
        ({"error": "unredacted_numbers"}, "aiMask"),
        ({"error": "retention_not_zero"}, "aiFailed"),
        (dict(GOOD, status="summary_only", rows=[]), "summary"),
        (dict(GOOD, status="no_transactions", rows=[]), "noRows"),
        (dict(GOOD, currency="unknown"), "currency"),
    ],
)
def test_convert_problems(monkeypatch, result, problem):
    assert convert_with(monkeypatch, result)[0] == {"problem": problem}


def test_convert_rejects_malformed_rows(monkeypatch):
    with pytest.raises(ValueError):
        convert_with(monkeypatch, dict(GOOD, rows=[["2026-06-01", "x"]]))


def test_convert_passes_parser_problems_through_without_network(monkeypatch):
    called = []
    monkeypatch.setattr(api, "remote_extract", lambda *a: called.append(a))
    out = api.convert(base64.b64encode(pdf([])).decode(), {})
    assert out == {"problem": "scan"} and called == []


def test_feature_is_off_unless_configured(monkeypatch):
    for name in ("MM_INSTALLED", "MM_EXTRACTOR_FD", "MM_EXTRACTOR_URL"):
        monkeypatch.delenv(name, raising=False)
    assert not api.extractor_enabled()
    monkeypatch.setenv("MM_INSTALLED", "1")
    monkeypatch.setenv("MM_EXTRACTOR_URL", URL)
    assert not api.extractor_enabled()
    monkeypatch.setenv("MM_EXTRACTOR_FD", "9")
    assert api.extractor_enabled()


def write_config(path, body, mode=0o600):
    path.write_text(json.dumps(body))
    os.chmod(path, mode)
    return path


def test_extractor_config(tmp_path):
    good = {"url": URL, "region": "us-east-1", "profile": "moneymotion-extractor"}
    assert isolation.extractor_config(tmp_path / "missing.json") is None
    # Legacy files stay valid and mean the Bedrock Lambda with its default model.
    assert isolation.extractor_config(write_config(tmp_path / "a.json", good)) == dict(
        good, provider="bedrock"
    )
    for bad in (
        dict(good, url="https://example.com/"),
        dict(good, region="eu-west-1"),
        dict(good, profile="$(rm)"),
        dict(good, extra=1),
    ):
        with pytest.raises(ValueError):
            isolation.extractor_config(write_config(tmp_path / "b.json", bad))
    with pytest.raises(ValueError, match="owner-only"):
        isolation.extractor_config(write_config(tmp_path / "c.json", good, 0o644))


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_extractor_sandbox_boundary(tmp_path):
    release, aws, data = tmp_path / "release", tmp_path / ".aws", tmp_path / "data"
    for d in (release, aws / "sso" / "cache", data):
        d.mkdir(parents=True)
    for name in ("extractor.py", "parser.py", "api.py"):
        (release / name).write_bytes((ROOT / name).read_bytes())
    (aws / "config").write_text("[profile mm]\n")
    (data / "ledger.db").write_text("ledger")
    legacy = {"url": URL, "region": "us-east-1", "profile": "mm"}
    config = isolation.extractor_config(write_config(tmp_path / "x.json", legacy))
    policy = isolation.extractor_policy(release, Path(sys.executable), config, tmp_path)
    assert policy == isolation.extractor_profile(release, Path(sys.executable), aws)
    code = """
import socket,sys
release,aws,data,port=sys.argv[1:5]
def denied(fn):
    try: fn()
    except PermissionError: return True
    return False
assert denied(lambda: open(data+'/ledger.db').read()), 'ledger readable'
assert denied(lambda: open(release+'/api.py').read()), 'release readable'
assert denied(lambda: open(aws+'/config','a')), 'aws config writable'
assert denied(lambda: socket.create_connection(('127.0.0.1',int(port)),timeout=1)), 'non-443 open'
open(aws+'/config').read()
open(aws+'/sso/cache/token.json','w').write('{}')
import botocore.session
"""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        subprocess.run(
            [
                "/usr/bin/sandbox-exec", "-p", policy, sys.executable, "-I", "-B",
                "-c", code, str(release), str(aws), str(data),
                str(listener.getsockname()[1]),
            ],
            env={},
            check=True,
        )  # fmt: skip
