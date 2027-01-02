"""Fail CI if workstation state, credentials or unintended build assets enter Git."""

import re
import subprocess
from pathlib import Path

DENY = re.compile(
    r"(^|/)(\.state|\.env[^/]*|\.aws|\.venv|node_modules|snapshots|keys|recoveries)(/|$)|\.(db.*|sqlite.*|csv|pdf|ofx|qfx|pem|key|der|p12|pfx|crt|enc|receipt|download|zip|gz|tar|xlsx?|log|plist|jsonl)$",
    re.I,
)
PUBLIC = set(
    "api.py start.py engine.py family.py instruments.py lots.py market.py parser.py ledger.py schema.sql uv.lock pyproject.toml package.json package-lock.json web/app.tsx web/app.css web/index.html".split()
)


def check():
    tracked = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    if any(DENY.search(f) or Path(f).is_symlink() for f in tracked if f):
        raise SystemExit("Restricted path in index. Inspect locally before publishing.")
    if Path(".dockerignore").read_text().splitlines() != [
        "**",
        *[
            "!" + name
            for name in "api.py start.py engine.py family.py instruments.py lots.py market.py parser.py ledger.py schema.sql uv.lock pyproject.toml package.json package-lock.json web/app.tsx web/app.css web/index.html".split()
        ],
    ]:
        raise SystemExit("Unexpected Docker context")
    for name in PUBLIC:
        if Path(name).is_symlink() or not Path(name).is_file():
            raise SystemExit("Unsafe build input")
    if any(
        "@sha256:" not in line
        for line in Path("Dockerfile").read_text().splitlines()
        if line.startswith("FROM ")
    ):
        raise SystemExit("Unpinned base image")


if __name__ == "__main__":
    check()
