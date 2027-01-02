"""Disposable same-subnet synthetic demo for testing on a trusted Wi-Fi network."""

import asyncio
import base64
import ipaddress
import os
import secrets
import subprocess
import time
from pathlib import Path

import uvicorn
from starlette.responses import Response

PORT = 8744
LIFETIME = 24 * 3600


def wifi(option):
    return subprocess.check_output(["/usr/sbin/ipconfig", *option], text=True).strip()


def network():
    address = wifi(["getifaddr", "en0"])
    mask = wifi(["getoption", "en0", "subnet_mask"])
    interface = ipaddress.IPv4Interface(f"{address}/{mask}")
    if not any(
        interface.network.subnet_of(ipaddress.ip_network(n))
        for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise RuntimeError("Connect to a private network first")
    return interface


class Gate:
    def __init__(self, app, subnet, password):
        self.app = app
        self.subnet = subnet
        self.header = b"Basic " + base64.b64encode(b"demo:" + password.encode())
        self.failures = {}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await Response(status_code=403)(scope, receive, send)
        peer = scope["client"][0]
        headers = {"Cache-Control": "no-store"}
        supplied = dict(scope["headers"]).get(b"authorization", b"")
        if ipaddress.ip_address(peer) not in self.subnet:
            status = 403
        elif secrets.compare_digest(supplied, self.header):
            self.failures.pop(peer, None)
            return await self.app(scope, receive, send)
        else:
            recent = [
                t for t in self.failures.get(peer, []) if time.monotonic() - t < 60
            ]
            if len(recent) >= 10:
                status = 429
            else:
                if supplied:
                    self.failures[peer] = recent + [time.monotonic()]
                headers["WWW-Authenticate"] = 'Basic realm="MoneyMotion demo"'
                status = 401
        return await Response(status_code=status, headers=headers)(scope, receive, send)


async def main():
    os.umask(0o077)
    os.chdir(Path(__file__).resolve().parent)
    net = network()
    root = Path(".state/phone")
    root.mkdir(parents=True, exist_ok=True)
    password = secrets.token_hex(6)
    os.environ.pop("DATABASE_URL", None)
    os.environ.update(
        MM_MODE="demo",
        MM_DB=str(root / "ledger.db"),
        MM_ORIGIN=f"http://{net.ip}:{PORT}",
    )
    import api
    import ledger

    ledger.initialize(True, api.today())
    server = uvicorn.Server(
        uvicorn.Config(
            Gate(api.app, net.network, password),
            host=str(net.ip),
            port=PORT,
            access_log=False,
            log_level="error",
            proxy_headers=False,
            ws="none",
            lifespan="off",
        )
    )
    task = asyncio.create_task(server.serve())
    while not server.started and not task.done():
        await asyncio.sleep(0.05)
    if not server.started:
        await task
        return
    code = root / "password"
    code.write_text(password)
    print(os.environ["MM_ORIGIN"], flush=True)
    try:
        await asyncio.wait({task}, timeout=LIFETIME)
    finally:
        server.should_exit = True
        await task
        code.unlink(missing_ok=True)


if __name__ == "__main__":
    asyncio.run(main())
