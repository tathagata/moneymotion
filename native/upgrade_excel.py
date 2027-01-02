"""One-time, additive runtime upgrade for the original Mac installation.

Run with the installed interpreter in isolated mode, from a reviewed kit. The
existing controller remains responsible for the ledger, staging and promotion.
"""

import hashlib
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

BEFORE = {
    "uv.lock": "ba00b06bbbc64b39f30fd405ad2f8bd4e2eaf118a9cb3f5fb16cd41e54ce543f",
    "pyproject.toml": "bf9e40367e0ab895527dd0d9efb8bbed33581896a16c5fb1fe67bae435d15f30",
}
AFTER = {
    "uv.lock": "9b0af33569645ad1b649517a8d5d5b700807f266aede8c48071b0c209a74affc",
    "pyproject.toml": "aa49f032236b813a84f19303586c111f4a2b8a9dd87f690a01e93b91a276fc50",
}
READERS = {"openpyxl", "xlrd", "et-xmlfile"}


def verified(folder, hashes):
    result = {}
    for name, expected in hashes.items():
        raw = (folder / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise RuntimeError("Unexpected dependency set. No upgrade performed.")
        result[name] = raw
    return result


def install(c, root, source, approved):
    control = root / "control"
    runtime = root / "runtime-env"
    site = runtime / "lib/python3.12/site-packages"
    c.require(c.digest(source) == approved, "Release digest mismatch")
    c.require(not (root / "freeze").exists(), "Updates frozen")
    current = verified(control, BEFORE)
    target = verified(source, AFTER)
    packages = tomllib.loads(target["uv.lock"].decode())["package"]
    with tempfile.TemporaryDirectory(dir=root / "runtime") as work:
        temp = Path(work)
        req = temp / "readers.txt"
        req.write_text(
            "".join(
                f"{p['name']}=={p['version']} --hash={p['wheels'][0]['hash']}\n"
                for p in packages
                if p["name"] in READERS
            )
        )
        staging = temp / "additions"
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--offline",
                "--no-deps",
                "--no-build",
                "--require-hashes",
                "--link-mode",
                "copy",
                "--target",
                str(staging),
                "-r",
                str(req),
            ],
            cwd=temp,
            check=True,
            env={k: os.environ[k] for k in ("HOME", "PATH")},
        )
        expected = {
            p["name"].replace("-", "_") + suffix
            for p in packages
            if p["name"] in READERS
            for suffix in ("", "-" + p["version"] + ".dist-info")
        }
        c.require(
            {
                f.name
                for f in staging.iterdir()
                if f.name != "bin" and not f.name.startswith(".")
            }
            == expected,
            "Unexpected reader files",
        )
        with c.storage.fence(root):
            c.require(not (root / "freeze").exists(), "Updates frozen")
            verified(control, BEFORE)
            c.require(
                all(
                    not (site / n).exists() and not (site / n).is_symlink()
                    for n in expected
                ),
                "Existing packages require manual review",
            )
            c.snapshot(root)
            with tempfile.TemporaryDirectory(dir=root / "runtime") as rollback:
                moved = []
                try:
                    for name in sorted(expected):
                        folder = staging / name
                        c.require(
                            folder.is_dir() and not folder.is_symlink(),
                            "Invalid package",
                        )
                        folder.rename(site / name)
                        moved.append(name)
                    subprocess.run(
                        [
                            runtime / "bin/python",
                            "-IB",
                            "-c",
                            "import openpyxl, xlrd, et_xmlfile",
                        ],
                        check=True,
                        env={},
                        cwd=temp,
                    )
                    for name, raw in target.items():
                        c.atomic(control / name, raw)
                    c.stage(root, source, approved)
                except BaseException:
                    for name, raw in current.items():
                        c.atomic(control / name, raw)
                    for name in moved:
                        (site / name).rename(Path(rollback) / name)
                    raise
    # Original release remains functional with the additive libraries.
    c.promote(root, approved)


if __name__ == "__main__":
    os.umask(0o077)
    home = Path.home() / "Library/Application Support/MoneyMotion"
    if not sys.flags.isolated or Path(sys.prefix) != home / "runtime-env":
        raise SystemExit("Use installed Python in isolated mode")
    sys.path.insert(0, str(home / "control"))
    import controller

    controller.host_check(home)
    install(controller, home, Path(__file__).resolve().parents[1], sys.argv[1])
    print("Excel reader update installed")
