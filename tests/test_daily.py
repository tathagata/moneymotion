import base64
import http.client
import json
import secrets
import shutil
import sys
from contextlib import closing
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag

import controller as c
import recovery
import storage


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "PORT", 18742)
    root = tmp_path.resolve()
    for name in ("data", "keys", "snapshots", "releases", "runtime", "control"):
        (root / name).mkdir(mode=0o700)
    src = Path(__file__).resolve().parents[1]
    shutil.copy(src / "uv.lock", root / "control")
    shutil.copy(src / "schema.sql", root / "control")
    build = c.stage(root, src, c.digest(src))
    c.initial(root, build, "America/New_York")
    return root, build


def test_fences(home):
    root, _ = home
    with storage.fence(root):
        with pytest.raises(BlockingIOError):
            with storage.fence(root):
                pass
    assert c.check_db(root) == (0, False)
    db = c.database(root)
    with closing(storage.connect(db)) as conn:
        conn.execute("pragma user_version=999")
        with pytest.raises(ValueError):
            storage.migrate(conn)
        assert storage.header(conn)[1] == 999
    db.rename(root / "preserved.db")
    with pytest.raises(ValueError):
        c.check_db(root)
    assert not db.exists()


def test_restore_and_key(home):
    root, _ = home
    c.activate(root)
    file = c.snapshot(root)
    restored = root / "restore.db"
    recovery.restore(file, restored, c.key(root))
    with pytest.raises(FileExistsError):
        recovery.restore(file, restored, c.key(root))
    with pytest.raises(InvalidTag):
        recovery.decrypt(file.read_bytes(), secrets.token_bytes(32))
    with closing(storage.connect(restored)) as db:
        storage.verify_schema(db)
        assert "bootstrap" not in json.loads(
            db.execute("select body from household").fetchone()[0]
        )


def test_tamper(home):
    root, build = home
    f = build / "api.py"
    f.chmod(0o600)
    f.write_text("changed")
    with pytest.raises(RuntimeError):
        c.promote(root, build.name)
    assert not (root / "current").exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_private_mac(home):
    root, build = home
    c.promote(root, build.name)
    token = c.activate(root)
    with c.serve(root, build) as (_, ctx, proc):
        cookie = ""

        def request(op, state=None, **data):
            nonlocal cookie
            connection = http.client.HTTPSConnection(
                "127.0.0.1", 18742, context=ctx, timeout=10
            )
            headers = {
                "Origin": "https://127.0.0.1:18742",
                "Content-Type": "application/json",
                "Cookie": cookie,
            }
            if state:
                headers["X-CSRF"] = state["csrf"]
            connection.request(
                "POST",
                "/api",
                json.dumps(dict(op=op, rev=state["rev"] if state else None, **data)),
                headers,
            )
            response = connection.getresponse()
            result = json.loads(response.read())
            assert response.status == 200, result
            if response.getheader("set-cookie"):
                value = response.getheader("set-cookie")
                assert "Secure" in value and "HttpOnly" in value
                cookie = value.split(";")[0]
            connection.close()
            return result

        request("login", user="Owner", password="invented family password", token=token)
        state = request("state")
        assert not state["demo"] and not state["accounts"]
        raw = f"date,description,amount,category,currency,id\n{state['day']},Synthetic,165.00,Income,USD,x".encode()
        j = request("discover", state, file=base64.b64encode(raw).decode(), mapping={})
        assert j["rows"][0][2] == 16500
        request(
            "account",
            state,
            opening=4500,
            currency="USD",
            name="Synthetic account",
            kind="Cash",
            start=state["day"],
            owner="Owner",
        )
        assert request("state")["cash"] == 4500
    before = c.check_db(root)
    snap = c.snapshot(root)
    c.promote(root, build.name)
    assert c.check_db(root) == before
    restored = root / "clean.db"
    recovery.restore(snap, restored, c.key(root))
    with closing(storage.connect(restored)) as db:
        assert db.execute("select count(*) from sessions").fetchone()[0] == 0
        assert (
            json.loads(db.execute("select body from household").fetchone()[0])[
                "accounts"
            ][0]["balance"]
            == 4500
        )


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_service_boundaries(home):
    import socket
    import subprocess

    import isolation

    root, build = home
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        for web in (False, True):
            policy = isolation.profile(
                [build] if web else [build / "parser.py"],
                [root / "data"] if web else [],
                web,
            )
            code = """
import socket,sys
for path in sys.argv[2:]:
    try:open(path,'rb')
    except PermissionError:continue
    raise RuntimeError('File boundary failed')
try:socket.create_connection(('127.0.0.1',int(sys.argv[1])),timeout=1)
except PermissionError:pass
else:raise RuntimeError('Network boundary failed')
"""
            blocked = [root / "keys/recovery.key", root / "identity"]
            if not web:
                blocked.extend([c.database(root), build / "api.py"])
            subprocess.run(
                [
                    "/usr/bin/sandbox-exec",
                    "-p",
                    policy,
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    code,
                    str(listener.getsockname()[1]),
                    *blocked,
                ],
                env={},
                check=True,
            )


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_bad_release(home, tmp_path):
    root, build = home
    c.promote(root, build.name)
    copy = root / "candidate"
    shutil.copytree(build, copy)
    shutil.copy(root / "control/uv.lock", copy)
    path = copy / "daily_server.py"
    path.chmod(0o600)
    path.write_text("raise SystemExit(3)")
    candidate = c.stage(root, copy, c.digest(copy))
    with pytest.raises(RuntimeError):
        c.promote(root, candidate.name)
    assert (root / "current").read_text() == build.name
    assert c.check_db(root) == (0, False)
    (root / "freeze").touch()
    with pytest.raises(RuntimeError):
        c.promote(root, build.name)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_version_switch_and_rollback(home):
    root, first = home
    c.promote(root, first.name)
    for n in range(3):
        copy = root / f"draft-{n}"
        shutil.copytree(first, copy)
        shutil.copy(root / "control/uv.lock", copy)
        path = copy / "dist/app.css"
        path.chmod(0o600)
        path.write_text(path.read_text() + f"\n/* synthetic revision {n} */")
        candidate = c.stage(root, copy, c.digest(copy))
        c.promote(root, candidate.name)
        assert (root / "current").read_text() == candidate.name
        with closing(storage.connect(c.database(root))) as db:
            db.execute("update household set revision=revision+1")
            db.commit()
    c.promote(root, (root / "previous").read_text())
    assert c.check_db(root) == (3, False)
    assert not any((root / "runtime").iterdir())


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_first_launch_in_browser(home):
    import hashlib
    import subprocess

    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    from test_statements import sample_excel, sample_pdf

    root, build = home
    token = c.activate(root)
    with c.serve(root, build):
        cert_path = next((root / "runtime").glob("*/server.pem"))
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        spki = cert.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        pin = base64.b64encode(hashlib.sha256(spki).digest()).decode()
        subprocess.run(
            ["node", "tests/owner.mjs"],
            check=True,
            input=json.dumps(
                dict(
                    token=token,
                    pin=pin,
                    pdf=base64.b64encode(sample_pdf()).decode(),
                    excel=base64.b64encode(sample_excel()).decode(),
                )
            ).encode(),
            timeout=35,
        )
    snap = c.snapshot(root)
    restored = c.restore_copy(root, snap)
    assert c.check_db(restored)[1]
    with closing(storage.connect(c.database(restored), readonly=True)) as db:
        assert db.execute("select count(*),sum(cash) from journal").fetchone() == (
            4,
            750,
        )


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
@pytest.mark.parametrize("configured", [False, True])
def test_ai_extraction_end_to_end_offline(
    home, tmp_path_factory, monkeypatch, configured
):
    """Real supervisor, sandboxes, text-mode parser and extractor child. No network:
    the throwaway ~/.aws has no credentials, so the request stops before any call."""
    from test_statements import pdf

    root, build = home
    user = tmp_path_factory.mktemp("user")
    (user / ".aws" / "sso" / "cache").mkdir(parents=True)
    (user / ".aws" / "config").write_text("[profile mm]\nregion = us-east-1\n")
    monkeypatch.setattr(c, "USER_HOME", user)
    if configured:
        config = root / "extractor.json"
        config.write_text(
            json.dumps(
                {
                    "url": "https://abcdefghijklmnopqrstuvwxyz012345.lambda-url.us-east-1.on.aws/",
                    "region": "us-east-1",
                    "profile": "mm",
                }
            )
        )
        config.chmod(0o600)
    c.promote(root, build.name)
    token = c.activate(root)
    statement = pdf(
        [
            "Example Bank   Account 123456789012",
            "2026-06-01   Coffee shop            5.25        94.75",
        ]
    )
    with c.serve(root, build) as (_, ctx, proc):
        cookie = ""

        def request(op, state=None, **data):
            nonlocal cookie
            connection = http.client.HTTPSConnection(
                "127.0.0.1", 18742, context=ctx, timeout=60
            )
            headers = {
                "Origin": "https://127.0.0.1:18742",
                "Content-Type": "application/json",
            }
            if cookie:
                headers["Cookie"] = cookie
            if state:
                headers["X-CSRF"] = state["csrf"]
            body = dict(op=op, rev=state["rev"] if state else None, **data)
            connection.request("POST", "/api", json.dumps(body), headers)
            response = connection.getresponse()
            result = json.loads(response.read())
            if response.getheader("set-cookie"):
                cookie = response.getheader("set-cookie").split(";")[0]
            connection.close()
            return response.status, result

        request("login", user="Owner", password="invented family password", token=token)
        _, state = request("state")
        assert state["extractor"] is configured
        file = base64.b64encode(statement).decode()
        status, discovered = request("discover", state, file=file, mapping={})
        assert discovered.get("problem") == "layout"
        status, converted = request("convert", state, file=file, options={})
        if configured:
            assert (status, converted) == (200, {"problem": "aiLogin"})
        else:
            assert status == 400 and "not configured" in converted["error"]
        # The optional worker never weakens the ledger: still readable and unchanged.
        assert request("state")[1]["accounts"] == []


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_ai_offer_in_browser(home, tmp_path_factory, monkeypatch):
    import hashlib
    import subprocess

    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    from test_statements import pdf

    root, build = home
    user = tmp_path_factory.mktemp("user")
    (user / ".aws" / "sso" / "cache").mkdir(parents=True)
    (user / ".aws" / "config").write_text("[profile mm]\nregion = us-east-1\n")
    monkeypatch.setattr(c, "USER_HOME", user)
    config = root / "extractor.json"
    config.write_text(
        json.dumps(
            {
                "url": "https://abcdefghijklmnopqrstuvwxyz012345.lambda-url.us-east-1.on.aws/",
                "region": "us-east-1",
                "profile": "mm",
            }
        )
    )
    config.chmod(0o600)
    token = c.activate(root)
    statement = pdf(
        ["Example Bank", "2026-06-01   Coffee shop            5.25        94.75"]
    )
    with c.serve(root, build):
        cert_path = next((root / "runtime").glob("*/server.pem"))
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        spki = cert.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        pin = base64.b64encode(hashlib.sha256(spki).digest()).decode()
        subprocess.run(
            ["node", "tests/ai.mjs"],
            check=True,
            input=json.dumps(
                dict(token=token, pin=pin, pdf=base64.b64encode(statement).decode())
            ).encode(),
            timeout=45,
        )
    with closing(storage.connect(c.database(root), readonly=True)) as db:
        assert db.execute("select count(*) from journal").fetchone() == (0,)
