"""First installation only. Subsequent application builds use the installed controller."""

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import controller as c  # noqa:E402


def main():
    os.umask(0o077)
    root = c.HOME
    app = Path.home() / "Applications/MoneyMotion.app"
    c.require(
        not root.exists() and not app.exists(),
        "Prior installation found. Use update instead.",
    )
    identity = c.digest(SOURCE)
    root.mkdir(mode=0o700, parents=True)
    for name in (
        "control",
        "data",
        "keys",
        "snapshots",
        "releases",
        "runtime",
        "recoveries",
    ):
        (root / name).mkdir()
    c.host_check(root)
    zone = Path("/etc/localtime").resolve().as_posix().split("/zoneinfo/")[-1]
    c.ZoneInfo(zone)
    for name in (
        "uv.lock",
        "pyproject.toml",
        "schema.sql",
        "engine.py",
        "controller.py",
        "isolation.py",
        "storage.py",
        "recovery.py",
    ):
        shutil.copyfile(SOURCE / name, root / "control" / name)
    # Independent environment, with copies instead of shared package-cache hardlinks.
    subprocess.run(
        [
            "uv",
            "sync",
            "--frozen",
            "--no-dev",
            "--no-install-project",
            "--link-mode",
            "copy",
            "--python",
            sys.executable,
        ],
        cwd=root / "control",
        env={
            "HOME": str(Path.home()),
            "PATH": os.environ["PATH"],
            "UV_PROJECT_ENVIRONMENT": str(root / "runtime-env"),
        },
        check=True,
    )
    build = c.stage(root, SOURCE, identity)
    c.initial(root, root / "control", zone)
    c.PYTHON = root / "runtime-env/bin/python"
    c.promote(root, build.name)
    executable = app / "Contents/MacOS"
    executable.mkdir(parents=True)
    shutil.copyfile(SOURCE / ".state/MoneyMotion", executable / "MoneyMotion")
    (executable / "MoneyMotion").chmod(0o700)
    info = dict(
        CFBundleExecutable="MoneyMotion",
        CFBundleName="MoneyMotion",
        CFBundleIdentifier="local.moneymotion.desktop",
        CFBundleVersion="1",
        CFBundleShortVersionString="1.0",
        CFBundlePackageType="APPL",
        NSHighResolutionCapable=True,
        NSAppTransportSecurity={"NSAllowsLocalNetworking": True},
    )
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    subprocess.run(
        [
            "/usr/bin/codesign",
            "--force",
            "--sign",
            "-",
            "--options",
            "runtime",
            str(app),
        ],
        check=True,
    )
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(app)], check=True)
    print("Installed", identity)


if __name__ == "__main__":
    main()
