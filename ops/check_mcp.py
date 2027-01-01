"""Exercise the actual demo server on disposable state, even on a fresh checkout."""

import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def check():
    root = Path.cwd()
    with TemporaryDirectory(dir=root) as tmp:
        kit = Path(tmp)
        for (
            name
        ) in "ledger engine parser family instruments lots market mcp_report".split():
            shutil.copyfile(root / f"{name}.py", kit / f"{name}.py")
        shutil.copyfile(root / "schema.sql", kit / "schema.sql")
        (kit / ".venv").symlink_to(root / ".venv")
        (kit / "mcp/dist").mkdir(parents=True)
        for (
            name
        ) in "test.js server.js package.json format.js card.html dist/card.js".split():
            shutil.copyfile(root / "mcp" / name, kit / "mcp" / name)
        (kit / "mcp/node_modules").symlink_to(root / "mcp/node_modules")
        db = kit / ".state/demo/ledger.db"
        db.parent.mkdir(parents=True)
        subprocess.run(
            [
                kit / ".venv/bin/python",
                "-EsB",
                "-c",
                "import ledger; ledger.initialize(True, '')",
            ],
            cwd=kit,
            env={"MM_DB": str(db)},
            check=True,
        )
        before = db.read_bytes()
        subprocess.run(["node", "mcp/test.js", "--browser"], cwd=kit, check=True)
        if db.read_bytes() != before:
            raise RuntimeError("Report modified the demo ledger")


if __name__ == "__main__":
    os.umask(0o077)
    check()
