"""Entrypoint invoked only by the local supervisor with an inherited parser channel."""

import os
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api  # noqa:E402
import ledger  # noqa:E402


def main():
    if (
        os.environ.get("MM_INSTALLED") != "1"
        or api.demo
        or api.origin not in ("https://127.0.0.1:8742", "https://127.0.0.1:18742")
    ):
        raise SystemExit("Local supervisor required")
    with ledger.transaction() as run:
        _, state = ledger.read(run)
        if state["demo"] is not False:
            raise SystemExit("Wrong ledger")
        ledger.dashboard(run, state)
    uvicorn.run(
        api.app,
        host="127.0.0.1",
        port=int(api.origin.split(":")[-1]),
        ssl_keyfile="server.key",
        ssl_certfile="server.pem",
        proxy_headers=False,
        access_log=False,
        log_level="critical",
        ws="none",
        limit_concurrency=16,
    )


if __name__ == "__main__":
    main()
