"""One-time upgrade that enables optional AI statement extraction on an existing install.

Run with the installed interpreter in isolated mode, from a reviewed kit, app closed:

    "$MM/runtime-env/bin/python" -IB native/upgrade_ai.py "$APPROVED" --check   # dry run
    "$MM/runtime-env/bin/python" -IB native/upgrade_ai.py "$APPROVED"

It adds four pure-Python wheels (botocore and its dependencies), fetched by the exact URL
and SHA-256 recorded in the reviewed uv.lock, to runtime-env without replacing any
installed package, replaces the supervisor files controller.py and
isolation.py, then stages and promotes the approved release with the new supervisor.
Every input is pinned by SHA-256. A verified snapshot is taken first. Any failure before
promotion restores the previous supervisor files and removes the added packages.

The new supervisor also runs the previous release unchanged: the AI worker starts only
when extractor.json exists, and the parser protocol change is backward compatible.
"""

import hashlib
import importlib.util
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

BEFORE = {
    "uv.lock": "9b0af33569645ad1b649517a8d5d5b700807f266aede8c48071b0c209a74affc",
    "pyproject.toml": "aa49f032236b813a84f19303586c111f4a2b8a9dd87f690a01e93b91a276fc50",
    "controller.py": "45d71db8579ba348dc25d3f438510b14feb8e24416ebe8463dad081f9b930921",
    "isolation.py": "ad81ec49354c1f31e224fdde3bc8de5f1b18f753b627067064d5d49dbcbd6c1c",
}
# The current kit. Installs that already ran this upgrade get later supervisor changes
# from native/upgrade_models.py instead.
AFTER = {
    "uv.lock": "a92d62418c7ee1516e2fec14db6374a94afe668e2da1e7ee3baeb2c0628840be",
    "pyproject.toml": "37874f60ec3877457f35d19fd15fbe6aabdc58809bcd9980a1a8a395b4add34b",
    "controller.py": "d75c57e86165f8a1777d37406e473b4124ffeeb78d361aa97add8f5057f3d0be",
    "isolation.py": "687c9200a36a4331774b83fbc5882bb2161d995a11808672a9ebac6ee4503dc1",
}
# Distribution name -> top-level import package it installs.
ADDITIONS = {
    "botocore": "botocore",
    "jmespath": "jmespath",
    "python-dateutil": "dateutil",
    "urllib3": "urllib3",
}
SMOKE = "import botocore.session, botocore.auth, jmespath, dateutil, urllib3"


def verified(folder, hashes):
    result = {}
    for name, expected in hashes.items():
        raw = (folder / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise RuntimeError(
                f"Unexpected {name}. This upgrade applies only to the known previous "
                "install. No changes were made."
            )
        result[name] = raw
    return result


def requirements(lock):
    packages = {p["name"]: p for p in tomllib.loads(lock.decode())["package"]}
    lines = []
    for name in sorted(ADDITIONS):
        wheels = packages[name].get("wheels", [])
        if len(wheels) != 1 or not wheels[0]["url"].endswith("-py3-none-any.whl"):
            raise RuntimeError(f"Expected one pure-Python wheel for {name}")
        # Exact wheel URL and SHA-256 from the reviewed lock: no index resolution,
        # so a freshly set-up kit works, and any byte change is refused.
        lines.append(f"{name} @ {wheels[0]['url']} --hash={wheels[0]['hash']}\n")
    return "".join(lines), {n: packages[n]["version"] for n in ADDITIONS}


def expected_entries(versions):
    return {top for top in ADDITIONS.values()} | {
        name.replace("-", "_") + "-" + version + ".dist-info"
        for name, version in versions.items()
    }


def stage_wheels(uv, lock, temp):
    text, versions = requirements(lock)
    req = temp / "additions.txt"
    req.write_text(text)
    staging = temp / "additions"
    subprocess.run(
        [
            uv, "pip", "install", "--no-deps", "--no-build",
            "--require-hashes", "--link-mode", "copy", "--python-version", "3.12",
            "--target", str(staging), "-r", str(req),
        ],
        cwd=temp,
        check=True,
        # Minimal environment; keep a custom uv cache location if one is set.
        env={
            k: os.environ[k]
            for k in ("HOME", "PATH", "UV_CACHE_DIR")
            if k in os.environ
        },
    )  # fmt: skip
    expected = expected_entries(versions)
    found = {
        f.name
        for f in staging.iterdir()
        if f.name != "bin" and not f.name.startswith(".")
    }
    if found != expected:
        raise RuntimeError("Unexpected package files. No changes were made.")
    return staging, expected


def load_controller(control):
    """Import the newly written supervisor, not the copy already in memory."""
    for name in ("controller", "isolation"):
        sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(
        "controller", control / "controller.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["controller"] = module
    spec.loader.exec_module(module)
    return module


def install(c, root, source, approved, uv="uv", check_only=False):
    control = root / "control"
    runtime = root / "runtime-env"
    site = runtime / "lib/python3.12/site-packages"
    c.require(not (root / "freeze").exists(), "Updates frozen")
    current = verified(control, BEFORE)
    target = verified(source, AFTER)
    c.require((source / "extractor.py").is_file(), "Kit is missing extractor.py")
    with tempfile.TemporaryDirectory(dir=root / "runtime") as work:
        temp = Path(work)
        staging, expected = stage_wheels(uv, target["uv.lock"], temp)
        c.require(
            not any((site / n).exists() or (site / n).is_symlink() for n in expected),
            "Existing packages require manual review",
        )
        if check_only:
            return "check passed: no changes made"
        with c.storage.fence(root):
            c.require(not (root / "freeze").exists(), "Updates frozen")
            verified(control, BEFORE)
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
                        [runtime / "bin/python", "-IB", "-c", SMOKE],
                        check=True,
                        env={},
                        cwd=temp,
                    )
                    for name, raw in target.items():
                        c.atomic(control / name, raw)
                    new = load_controller(control)
                    new.require(
                        new.digest(source) == approved, "Release digest mismatch"
                    )
                    new.stage(root, source, approved)
                except BaseException:
                    for name, raw in current.items():
                        c.atomic(control / name, raw)
                    for name in moved:
                        (site / name).rename(Path(rollback) / name)
                    load_controller(control)
                    raise
    # Preflight on disposable state, backup and atomic pointer switch, as in ctl update.
    new.promote(root, approved)
    return "AI extraction support installed; previous release kept for rollback"


if __name__ == "__main__":
    os.umask(0o077)
    home = Path.home() / "Library/Application Support/MoneyMotion"
    if not sys.flags.isolated or Path(sys.prefix) != home / "runtime-env":
        raise SystemExit("Use installed Python in isolated mode")
    if len(sys.argv) not in (2, 3) or (len(sys.argv) == 3 and sys.argv[2] != "--check"):
        raise SystemExit("Usage: upgrade_ai.py APPROVED_DIGEST [--check]")
    sys.path.insert(0, str(home / "control"))
    import controller

    controller.host_check(home)
    print(
        install(
            controller,
            home,
            Path(__file__).resolve().parents[1],
            sys.argv[1],
            check_only=len(sys.argv) == 3,
        )
    )
