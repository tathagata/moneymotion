"""Local-only control plane. Never link this module into a public image."""

import hashlib
import http.client
import ipaddress
import json
import os
import secrets
import shutil
import signal
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

sys.path.insert(0, str(Path(__file__).resolve().parent))
import isolation  # noqa:E402
import recovery  # noqa:E402
import storage  # noqa:E402

HOME = Path.home() / "Library/Application Support/MoneyMotion"
USER_HOME = Path.home()  # ~/.aws for the optional AI extractor
FILES = "api.py engine.py family.py instruments.py lots.py ledger.py market.py parser.py extractor.py storage.py isolation.py daily_server.py schema.sql web/index.html dist/app.css dist/app.js".split()
PYTHON = Path(sys.executable)
PORT = 8742


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def host_check(root):
    require(sys.platform == "darwin", "Requires macOS")
    status = subprocess.check_output(["/usr/bin/fdesetup", "status"], text=True)
    require(
        "FileVault is On" in status and "progress" not in status.lower(),
        "FileVault must be fully enabled",
    )
    require(
        root.resolve() == root and root.stat().st_dev == Path("/Users").stat().st_dev,
        "Use internal storage",
    )
    for d in (
        root,
        root / "data",
        root / "keys",
        root / "snapshots",
        root / "releases",
    ):
        require(
            not d.is_symlink()
            and d.stat().st_uid == os.getuid()
            and not d.stat().st_mode & 0o077,
            "Unexpected local permissions",
        )


def digest(folder):
    h = hashlib.sha256()
    for name in FILES:
        path = folder / name
        require(path.is_file() and path.resolve() == path, "Unsafe release entry")
        h.update(name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def release(root, identity):
    require(
        len(identity) == 64 and all(c in "0123456789abcdef" for c in identity),
        "Invalid release",
    )
    path = root / "releases" / identity
    require(digest(path) == identity, "Release changed after approval")
    require(
        set(f.relative_to(path).as_posix() for f in path.rglob("*") if not f.is_dir())
        == set(FILES),
        "Unexpected release files",
    )
    return path


def atomic(path, data):
    tmp = path.with_name("." + secrets.token_hex(16))
    recovery.write(tmp, data)
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def stage(root, source, expected):
    require(digest(source) == expected, "Source changed since review")
    require(
        (source / "schema.sql").read_bytes()
        == (root / "control/schema.sql").read_bytes(),
        "Schema change needs an offline migration",
    )
    require(
        (source / "uv.lock").read_bytes() == (root / "control/uv.lock").read_bytes(),
        "Review runtime dependency update separately",
    )
    dest = root / "releases" / expected
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=root / "releases") as scratch:
            temp = Path(scratch) / "build"
            for name in FILES:
                target = temp / name
                target.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(source / name, target)
                target.chmod(0o400)
            require(digest(temp) == expected, "Incomplete staging")
            temp.rename(dest)
    return release(root, expected)


def database(root):
    return root / "data/ledger.db"


def key(root):
    file = root / "keys/recovery.key"
    require(
        not file.is_symlink() and file.stat().st_mode & 0o077 == 0,
        "Recovery key permissions",
    )
    raw = file.read_bytes()
    require(
        len(raw) == 32
        and hashlib.sha256(raw).hexdigest() == (root / "key-id").read_text(),
        "Unexpected recovery key",
    )
    return raw


def check_db(root):
    with closing(storage.connect(database(root), readonly=True)) as db:
        storage.verify_schema(db)
        db.execute("begin")
        recovery.validate(db)
        rev, body = db.execute("select revision,body from household").fetchone()
        state = json.loads(body)
        require(
            state["demo"] is False
            and state["installation"] == (root / "identity").read_text(),
            "Wrong ledger",
        )
        return rev, "Owner" in state["members"]


def initial(root, source, zone):
    ZoneInfo(zone)
    require(
        not (root / "identity").exists() and not database(root).exists(),
        "Already initialized",
    )
    identity = secrets.token_hex(16)
    recovery.write(root / "identity", identity.encode())
    recovery.write(root / "timezone", zone.encode())
    raw = secrets.token_bytes(32)
    recovery.write(root / "keys/recovery.key", raw)
    recovery.write(root / "key-id", hashlib.sha256(raw).hexdigest().encode())
    # No imported project code executes in the supervisor.
    state = dict(
        day=str(datetime.now(ZoneInfo(zone)).date()),
        demo=False,
        installation=identity,
        accounts=[],
        batches=[],
        policy=None,
        version=0,
        fx=0,
        fxDate="",
        plans=[],
        notes=[],
        proposal=None,
        members={},
        review={},
    )
    path = database(root)
    recovery.write(path, b"")
    with closing(sqlite3.connect(path)) as db:
        db.executescript((source / "schema.sql").read_text())
        db.execute("insert into household values(1,0,?)", (json.dumps(state),))
        db.commit()
        storage.migrate(db)
    check_db(root)


def snapshot(root):
    check_db(root)
    require(
        shutil.disk_usage(root).free > max(database(root).stat().st_size * 4, 64 << 20),
        "Insufficient backup space",
    )
    target = root / "snapshots" / (secrets.token_hex(24) + ".enc")
    recovery.backup(database(root), target, key(root))
    return target


def activate(root):
    with closing(storage.connect(database(root))) as db:
        db.execute("begin immediate")
        state = json.loads(db.execute("select body from household").fetchone()[0])
        token = ""
        if "Owner" not in state["members"]:
            token = secrets.token_urlsafe()
            state["bootstrap"] = [
                hashlib.sha256(token.encode()).hexdigest(),
                int(time.time()) + 900,
            ]
            db.execute("update household set body=?", (json.dumps(state),))
        db.execute("delete from sessions")
        db.commit()
        return token


def certificate(folder):
    private = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name(
        [x509.NameAttribute(x509.NameOID.COMMON_NAME, "MoneyMotion Loopback")]
    )
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(private.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=2))
        .not_valid_after(now + timedelta(days=7))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(private, hashes.SHA256())
    )
    recovery.write(
        folder / "server.key",
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    recovery.write(folder / "server.pem", cert.public_bytes(serialization.Encoding.PEM))
    return cert.fingerprint(hashes.SHA256()).hex()


@contextmanager
def serve(root, build):
    with tempfile.TemporaryDirectory(dir=root / "runtime") as tmp:
        work = Path(tmp)
        pin = certificate(work)
        for name in ("web", "dist"):
            (work / name).symlink_to(build / name)
        policy = isolation.profile(
            [build, work, PYTHON.parent.parent],
            write=[root / "data"],
            web=True,
            port=PORT,
        )
        parent, child = socket.socketpair()
        env = {
            "MM_MODE": "private",
            "MM_INSTALLED": "1",
            "MM_ZONE": (root / "timezone").read_text(),
            "MM_ORIGIN": f"https://127.0.0.1:{PORT}",
            "MM_DB": str(database(root)),
            "MM_PARSER_FD": str(child.fileno()),
        }
        worker = threading.Thread(
            target=isolation.worker, args=(parent, build, PYTHON), daemon=True
        )
        worker.start()
        # Optional AI extraction: off unless the owner created extractor.json.
        extractor = isolation.extractor_config(root / "extractor.json")
        passed = [child.fileno()]
        if extractor:
            ai_parent, ai_child = socket.socketpair()
            env["MM_EXTRACTOR_FD"] = str(ai_child.fileno())
            passed.append(ai_child.fileno())
            threading.Thread(
                target=isolation.extractor_worker,
                args=(ai_parent, build, PYTHON, extractor, USER_HOME),
                daemon=True,
            ).start()
        try:
            with subprocess.Popen(
                [
                    "/usr/bin/sandbox-exec",
                    "-p",
                    policy,
                    str(PYTHON),
                    "-I",
                    "-B",
                    str(build / "daily_server.py"),
                ],
                env=env,
                cwd=work,
                pass_fds=tuple(passed),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
            ) as process:
                child.close()
                if extractor:
                    ai_child.close()
                try:
                    ctx = ssl.create_default_context(cafile=str(work / "server.pem"))
                    for _ in range(100):
                        require(
                            process.poll() is None, "Candidate stopped during readiness"
                        )
                        try:
                            c = http.client.HTTPSConnection(
                                "127.0.0.1", PORT, context=ctx, timeout=2
                            )
                            c.request("GET", "/")
                            status = c.getresponse().status
                            require(status == 200, f"App unavailable ({status})")
                            c.close()
                            break
                        except ConnectionRefusedError:
                            time.sleep(0.1)
                    else:
                        raise RuntimeError("Readiness timeout")
                    yield pin, ctx, process
                finally:
                    if process.poll() is None:
                        process.terminate()
                    try:
                        process.wait(6)
                    except subprocess.TimeoutExpired:
                        process.kill()
        finally:
            child.close()
            worker.join(1)
            parent.close()


def restore_copy(root, source):
    # Never replace the active file from a timer, updater or download.
    candidate = root / "recoveries" / secrets.token_hex(16)
    (candidate / "data").mkdir(parents=True, mode=0o700)
    recovery.write(candidate / "identity", (root / "identity").read_bytes())
    recovery.restore(source, database(candidate), key(root))
    _, claimed = check_db(candidate)
    require(claimed, "Snapshot predates owner setup")
    return candidate


def promote(root, identity):
    with storage.fence(root):
        require(not (root / "freeze").exists(), "Updates frozen")
        candidate = release(root, identity)
        current = root / "current"
        old = current.read_text() if current.exists() else None
        check_db(root)
        snapshot(root)
        # Preflight on a blank private-format installation, with no real records.
        with tempfile.TemporaryDirectory(dir=root / "runtime") as scratch:
            sandbox = Path(scratch)
            for directory in ("data", "keys", "snapshots", "runtime"):
                (sandbox / directory).mkdir(mode=0o700)
            initial(sandbox, root / "control", (root / "timezone").read_text())
            with serve(sandbox, candidate):
                check_db(sandbox)
        require(digest(candidate) == identity, "Changed during testing")
        check_db(root)
        if old and old != identity:
            atomic(root / "previous", old.encode())
        atomic(current, identity.encode())


def session(root):
    with storage.fence(root):
        build = release(root, (root / "current").read_text())
        rev, claimed = check_db(root)
        key(root)
        if claimed:
            snapshot(root)
        token = activate(root)
        stop = threading.Event()
        for sig in [signal.SIGINT, signal.SIGTERM]:
            signal.signal(sig, lambda *_: stop.set())
        with serve(root, build) as (pin, _, proc):
            # Private pipe to the installed desktop window only.
            require(not sys.stdout.isatty(), "Use the Mac application")
            print(json.dumps(dict(pin=pin, token=token)), flush=True)
            try:
                while not stop.wait(15):
                    require(proc.poll() is None, "Server stopped")
                    with closing(storage.connect(database(root), readonly=True)) as db:
                        latest = db.execute(
                            "select revision from household"
                        ).fetchone()[0]
                    if latest != rev:
                        snapshot(root)
                        rev = latest
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(10)
                if check_db(root)[0] != rev:
                    snapshot(root)


def main():
    os.umask(0o077)
    root = HOME
    host_check(root)
    action = sys.argv[1]
    if action == "window":
        session(root)
    elif action == "restore-copy":
        print(restore_copy(root, Path(sys.argv[2])))
    elif action == "backup":
        print(snapshot(root).name)
    elif action == "status":
        _, claimed = check_db(root)
        print("Activated" if claimed else "Owner setup pending")
        print("Release", (root / "current").read_text())
        print("Frozen", (root / "freeze").exists())
        print("Verified local snapshots", len(list((root / "snapshots").glob("*.enc"))))
    elif action == "freeze":
        atomic(root / "freeze", b"1")
    elif action == "resume":
        (root / "freeze").unlink(missing_ok=True)
    elif action == "rollback":
        promote(root, (root / "previous").read_text())
    elif action == "update":
        stage(root, Path(sys.argv[2]).resolve(), sys.argv[3])
        promote(root, sys.argv[3])
    else:
        raise RuntimeError("Unknown command")


if __name__ == "__main__":
    main()
