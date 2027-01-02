"""The one-time AI-extraction upgrade: pins, dry run, install, promotion and rollback.

The end-to-end cases build a disposable install with a simulated previous supervisor and
an empty runtime virtualenv, then run the real upgrade against it. No household data.
"""

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import controller as c
from native import upgrade_ai as u

SRC = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_after_pins_match_this_kit():
    # Fails when controller.py, isolation.py or the lock change without updating the pins.
    assert {name: sha(SRC / name) for name in u.AFTER} == u.AFTER


def test_requirements_are_the_four_hash_pinned_pure_wheels():
    text, versions = u.requirements((SRC / "uv.lock").read_bytes())
    lines = text.splitlines()
    assert [line.split(" @ ")[0] for line in lines] == sorted(u.ADDITIONS)
    assert all(
        " @ https://files.pythonhosted.org/" in line
        and line.split(" --hash=")[0].endswith("-py3-none-any.whl")
        and " --hash=sha256:" in line
        for line in lines
    )
    assert u.expected_entries(versions) >= {
        "botocore",
        "dateutil",
        "jmespath",
        "urllib3",
    }


def test_refuses_unknown_previous_install(tmp_path):
    (tmp_path / "uv.lock").write_text("something else")
    with pytest.raises(RuntimeError, match="No changes were made"):
        u.verified(tmp_path, {"uv.lock": u.BEFORE["uv.lock"]})


PREVIOUS = (
    "5d0a945"  # last commit before AI extraction; stands in for the old supervisor
)


@pytest.fixture
def old_install(tmp_path, monkeypatch):
    if not shutil.which("uv"):
        pytest.skip("uv required")
    try:
        old = {
            name: subprocess.run(
                ["git", "show", f"{PREVIOUS}:{name}"],
                cwd=SRC,
                capture_output=True,
                check=True,
            ).stdout
            for name in u.BEFORE
        }
    except subprocess.CalledProcessError:
        pytest.skip("previous commit not available (shallow clone)")
    monkeypatch.setattr(c, "PORT", 18742)
    root = tmp_path.resolve()
    for name in ("data", "keys", "snapshots", "releases", "runtime", "control"):
        (root / name).mkdir(mode=0o700)
    shutil.copy(SRC / "uv.lock", root / "control")
    shutil.copy(SRC / "schema.sql", root / "control")
    build = c.stage(root, SRC, c.digest(SRC))
    c.initial(root, build, "America/New_York")
    c.promote(root, build.name)
    for name, raw in old.items():
        (root / "control" / name).write_bytes(raw)
    subprocess.run(
        [Path(sys.base_prefix) / "bin/python3.12", "-m", "venv", "--without-pip", root / "runtime-env"],
        check=True,
    )  # fmt: skip
    monkeypatch.setattr(
        u, "BEFORE", {n: hashlib.sha256(r).hexdigest() for n, r in old.items()}
    )
    reload = u.load_controller

    def isolated_reload(control):
        # The upgrade imports a fresh controller. Keep it off 8742, where a real
        # installed app may be listening.
        module = reload(control)
        module.PORT = 18742
        return module

    monkeypatch.setattr(u, "load_controller", isolated_reload)
    yield root
    reload(SRC)  # leave the repository controller imported for other tests


def site(root):
    return root / "runtime-env/lib/python3.12/site-packages"


def control_state(root):
    return {n: sha(root / "control" / n) for n in u.BEFORE}


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_check_only_changes_nothing(old_install):
    before = (
        control_state(old_install),
        sorted(p.name for p in site(old_install).iterdir()),
    )
    assert "no changes" in u.install(
        c, old_install, SRC, c.digest(SRC), check_only=True
    )
    assert (
        control_state(old_install),
        sorted(p.name for p in site(old_install).iterdir()),
    ) == before


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_upgrade_installs_and_promotes(old_install):
    approved = c.digest(SRC)
    snapshots = len(list((old_install / "snapshots").glob("*.enc")))
    assert "installed" in u.install(c, old_install, SRC, approved)
    assert control_state(old_install) == u.AFTER
    assert {"botocore", "dateutil", "jmespath", "urllib3"} <= {
        p.name for p in site(old_install).iterdir()
    }
    assert (old_install / "current").read_text() == approved
    assert (old_install / "releases" / approved / "extractor.py").is_file()
    assert len(list((old_install / "snapshots").glob("*.enc"))) > snapshots
    subprocess.run(
        [old_install / "runtime-env/bin/python", "-IB", "-c", u.SMOKE],
        check=True,
        env={},
    )


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox required")
def test_failure_rolls_back_supervisor_and_packages(old_install):
    before = control_state(old_install)
    current = (old_install / "current").read_text()
    with pytest.raises(RuntimeError, match="Release digest mismatch"):
        u.install(c, old_install, SRC, "0" * 64)
    assert control_state(old_install) == before
    assert not {"botocore", "dateutil", "jmespath", "urllib3"} & {
        p.name for p in site(old_install).iterdir()
    }
    assert (old_install / "current").read_text() == current
