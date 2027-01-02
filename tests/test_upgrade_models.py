"""The one-time model-choice upgrade: pins, dry run, install, promotion and rollback.

The end-to-end cases build a disposable install whose supervisor is the one
native/upgrade_ai.py installs, then run the real upgrade against it. No household data.
Supervisors started here use the test port 18742, never the real app's 8742.
"""

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import controller as c
from native import upgrade_ai
from native import upgrade_models as u

SRC = Path(__file__).resolve().parents[1]
# Last commit whose supervisor is exactly what upgrade_ai.py installed.
PREVIOUS = "cb2e5e1"
LOCAL = {"provider": "local", "endpoint": "http://127.0.0.1:11434/v1", "model": "m:1"}
LEGACY = {
    "url": "https://" + "a" * 32 + ".lambda-url.us-east-1.on.aws/",
    "region": "us-east-1",
    "profile": "moneymotion-extractor",
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def old_files():
    try:
        return {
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


def test_after_pins_match_this_kit():
    # Fails when controller.py, isolation.py or the lock change without updating the pins.
    assert {name: sha(SRC / name) for name in u.AFTER} == u.AFTER


def test_only_isolation_changes():
    assert u.CHANGED == ["isolation.py"]
    assert {n: u.BEFORE[n] for n in ("uv.lock", "pyproject.toml", "controller.py")} == {
        n: u.AFTER[n] for n in ("uv.lock", "pyproject.toml", "controller.py")
    }


def test_before_pins_are_the_supervisor_upgrade_ai_installed():
    old = old_files()
    assert {n: hashlib.sha256(r).hexdigest() for n, r in old.items()} == u.BEFORE
    # upgrade_ai.py itself installs this branch's supervisor directly, with the same lock.
    assert {n: upgrade_ai.AFTER[n] for n in u.AFTER} == u.AFTER


def test_refuses_unknown_previous_install(tmp_path):
    (tmp_path / "isolation.py").write_text("something else")
    with pytest.raises(RuntimeError, match="No changes were made"):
        u.verified(tmp_path, {"isolation.py": u.BEFORE["isolation.py"]})


def write_config(root, config):
    path = root / "extractor.json"
    path.write_text(json.dumps(config))
    path.chmod(0o600)


@pytest.fixture
def old_install(tmp_path, monkeypatch):
    if sys.platform != "darwin":
        pytest.skip("macOS sandbox required")
    old = old_files()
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


def control_state(root):
    return {n: sha(root / "control" / n) for n in u.BEFORE}


def tree(root):
    return sorted(
        (str(p.relative_to(root)), p.stat().st_mtime_ns)
        for p in root.rglob("*")
        if p.is_file()
    )


def test_refuses_unknown_supervisor_and_changes_nothing(old_install):
    (old_install / "control/isolation.py").write_bytes(b"# tampered\n")
    before = tree(old_install)
    with pytest.raises(RuntimeError, match="No changes were made"):
        u.install(c, old_install, SRC, c.digest(SRC))
    assert tree(old_install) == before


def test_refuses_config_the_new_supervisor_rejects(old_install):
    write_config(old_install, dict(LOCAL, endpoint="http://127.0.0.1:8742/v1"))
    before = tree(old_install)
    with pytest.raises(RuntimeError, match="No changes were made"):
        u.install(c, old_install, SRC, c.digest(SRC), check_only=True)
    with pytest.raises(RuntimeError, match="No changes were made"):
        u.install(c, old_install, SRC, c.digest(SRC))
    assert tree(old_install) == before


def test_check_only_changes_nothing(old_install):
    write_config(old_install, LEGACY)
    before = tree(old_install)
    result = u.install(c, old_install, SRC, c.digest(SRC), check_only=True)
    assert "no changes" in result and "extractor.json kept (bedrock)" in result
    assert tree(old_install) == before


def test_upgrade_installs_and_accepts_a_local_model(old_install):
    approved = c.digest(SRC)
    previous = (old_install / "current").read_text()
    snapshots = len(list((old_install / "snapshots").glob("*.enc")))
    # The previous supervisor rejects the new provider shape.
    spec = importlib.util.spec_from_file_location(
        "previous_isolation", old_install / "control/isolation.py"
    )
    previous_isolation = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(previous_isolation)
    write_config(old_install, LOCAL)
    with pytest.raises(ValueError):
        previous_isolation.extractor_config(old_install / "extractor.json")
    config = (old_install / "extractor.json").read_bytes()

    assert "installed" in u.install(c, old_install, SRC, approved)
    assert control_state(old_install) == u.AFTER
    assert (old_install / "current").read_text() == approved
    assert (old_install / "extractor.json").read_bytes() == config
    assert len(list((old_install / "snapshots").glob("*.enc"))) > snapshots
    if previous != approved:
        assert (old_install / "previous").read_text() == previous

    # The installed supervisor serves the release with the local provider configured.
    new = u.load_controller(old_install / "control")
    assert new.isolation.extractor_config(old_install / "extractor.json") == LOCAL
    with new.serve(old_install, new.release(old_install, approved)) as (_, _, proc):
        assert proc.poll() is None


def test_failure_rolls_back_supervisor(old_install, monkeypatch):
    before = control_state(old_install)
    current = (old_install / "current").read_text()
    reload = u.load_controller

    def failing_stage(control):
        module = reload(control)
        if sha(control / "isolation.py") == u.AFTER["isolation.py"]:

            def stage(*_):
                raise RuntimeError("injected failure")

            module.stage = stage
        return module

    monkeypatch.setattr(u, "load_controller", failing_stage)
    with pytest.raises(RuntimeError, match="injected failure"):
        u.install(c, old_install, SRC, c.digest(SRC))
    assert control_state(old_install) == before
    assert (old_install / "current").read_text() == current
