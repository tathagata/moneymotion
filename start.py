import ipaddress
import os
import secrets
import ssl
import subprocess
import sys
from pathlib import Path

import uvicorn

os.umask(0o077)
mode = sys.argv[1]
if mode not in ("demo", "private"):
    sys.exit("Choose demo or private")
os.environ["MM_MODE"] = mode
container = (
    mode == "demo"
    and os.getenv("MM_CONTAINER") == "demo"
    and Path("/.dockerenv").exists()
)
if not container:
    os.environ.pop("DATABASE_URL", None)
bind = "0.0.0.0" if container else "127.0.0.1"
tls = {}

folder = (
    Path(os.getenv("MM_TEST_ROOT", ".state") if mode == "demo" else ".state") / mode
)
folder.mkdir(parents=True, exist_ok=True)
os.environ["MM_DB"] = str(folder / "ledger.db")
port = int(os.getenv("MM_DEMO_PORT", "8741")) if mode == "demo" else 8742
os.environ["MM_ORIGIN"] = f"http://127.0.0.1:{port}"
if mode == "private":
    bind = os.getenv("MM_PRIVATE_IP", "127.0.0.1")
    addr = ipaddress.IPv4Address(bind)
    tls = {
        "ssl_certfile": str(folder / "server.pem"),
        "ssl_keyfile": str(folder / "server.key"),
    }
    if not addr.is_loopback:
        if not any(
            addr in ipaddress.ip_network(n)
            for n in ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
        ):
            sys.exit("Private IPv4 address required")
        tls.update(
            ssl_ca_certs=str(folder / "clients.pem"), ssl_cert_reqs=ssl.CERT_REQUIRED
        )
    if not all(Path(v).is_file() for v in tls.values() if isinstance(v, str)):
        sys.exit("Set up TLS first. See docs/operations.md")
    if (folder / "server.key").stat().st_mode & 0o077:
        sys.exit("Use mode 600 for the TLS key")
    os.environ["MM_ORIGIN"] = f"https://{bind}:{port}"
import api  # noqa: E402
import ledger  # noqa: E402

bootstrap = ""
if mode == "private":
    if (
        sys.platform != "darwin"
        or os.getenv("DATABASE_URL")
        or "FileVault is On"
        not in subprocess.check_output(["fdesetup", "status"], text=True)
        or os.stat(folder).st_dev != os.stat("/Users").st_dev
    ):
        sys.exit("Private preview requires Mac internal storage with FileVault")
    if not (folder / "ledger.db").exists() or "--bootstrap" in sys.argv:
        secret = secrets.token_urlsafe()
        bootstrap = [api.hashkey(secret), api.now() + 900]
        with ledger.transaction() as run:
            if run(
                "select count(*) from sqlite_master where name='household'"
            ).fetchone()[0]:
                rev, s = ledger.read(run)
                if "Owner" in s["members"]:
                    sys.exit("Already activated")
                s["bootstrap"] = bootstrap
                ledger.save(run, rev, s)
        with open(folder / "activation", "w") as f:
            f.write(secret)
        print("Single-use code in .state/private/activation for 15 minutes")
ledger.initialize(mode == "demo", api.today(), bootstrap)
print(os.environ["MM_ORIGIN"], flush=True)
uvicorn.run(
    api.app,
    host=bind,
    **tls,
    port=port,
    access_log=False,
    log_level="error",
    proxy_headers=False,
)
