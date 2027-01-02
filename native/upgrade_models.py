"""One-time upgrade that lets extractor.json choose the AI model on an existing install.

Run with the installed interpreter in isolated mode, from a reviewed kit, app closed:

    "$MM/runtime-env/bin/python" -IB native/upgrade_models.py "$APPROVED" --check   # dry run
    "$MM/runtime-env/bin/python" -IB native/upgrade_models.py "$APPROVED"

It applies only to an install whose supervisor is exactly what native/upgrade_ai.py
installed. It replaces the supervisor file isolation.py (extractor.json may now choose
Bedrock with a model, or a local OpenAI-compatible server reached over loopback only),
then stages and promotes the approved release with the new supervisor. controller.py,
the dependency lock and the runtime packages stay as they are. Every input is pinned by
SHA-256. A verified snapshot is taken first. Any failure before promotion restores the
previous supervisor files.

An existing extractor.json is left untouched. The legacy {"url", "region", "profile"}
file stays valid and keeps meaning Bedrock with the Lambda's default model; the upgrade
refuses to start if the new supervisor would reject the file that is there now.
"""

import hashlib
import importlib.util
import os
import sys
from pathlib import Path

# The supervisor and lock that native/upgrade_ai.py installs.
BEFORE = {
    "uv.lock": "a92d62418c7ee1516e2fec14db6374a94afe668e2da1e7ee3baeb2c0628840be",
    "pyproject.toml": "37874f60ec3877457f35d19fd15fbe6aabdc58809bcd9980a1a8a395b4add34b",
    "controller.py": "d75c57e86165f8a1777d37406e473b4124ffeeb78d361aa97add8f5057f3d0be",
    "isolation.py": "6ce06fadcb1ab5320f690a2a06170971a337aba8b3e6a960de00f9033b944ee7",
}
# Only isolation.py changes; the lock and controller.py must stay byte-identical.
AFTER = {
    "uv.lock": "a92d62418c7ee1516e2fec14db6374a94afe668e2da1e7ee3baeb2c0628840be",
    "pyproject.toml": "37874f60ec3877457f35d19fd15fbe6aabdc58809bcd9980a1a8a395b4add34b",
    "controller.py": "d75c57e86165f8a1777d37406e473b4124ffeeb78d361aa97add8f5057f3d0be",
    "isolation.py": "687c9200a36a4331774b83fbc5882bb2161d995a11808672a9ebac6ee4503dc1",
}
CHANGED = sorted(name for name in AFTER if AFTER[name] != BEFORE[name])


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


def config_check(source, root):
    """Validate an existing extractor.json with the kit's (pinned) isolation.py."""
    path = root / "extractor.json"
    if not path.exists():  # the supervisor's own test for "feature off"
        return "no extractor.json; AI extraction stays off"
    spec = importlib.util.spec_from_file_location(
        "upgrade_models_isolation", source / "isolation.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        config = module.extractor_config(path)
    except Exception:
        # Never echo the file's contents.
        raise RuntimeError(
            "The new supervisor would reject the existing extractor.json. "
            "No changes were made."
        ) from None
    return f"existing extractor.json kept ({config['provider']})"


def install(c, root, source, approved, check_only=False):
    control = root / "control"
    c.require(not (root / "freeze").exists(), "Updates frozen")
    current = verified(control, BEFORE)
    target = verified(source, AFTER)
    c.require((source / "extractor.py").is_file(), "Kit is missing extractor.py")
    c.require(c.digest(source) == approved, "Release digest mismatch")
    note = config_check(source, root)
    if check_only:
        return f"check passed: no changes made; {note}"
    with c.storage.fence(root):
        c.require(not (root / "freeze").exists(), "Updates frozen")
        verified(control, BEFORE)
        c.snapshot(root)
        try:
            for name in CHANGED:
                c.atomic(control / name, target[name])
            new = load_controller(control)
            new.require(new.digest(source) == approved, "Release digest mismatch")
            new.stage(root, source, approved)
        except BaseException:
            for name in CHANGED:
                c.atomic(control / name, current[name])
            load_controller(control)
            raise
    # Preflight on disposable state, backup and atomic pointer switch, as in ctl update.
    new.promote(root, approved)
    return f"model choice support installed; previous release kept for rollback; {note}"


if __name__ == "__main__":
    os.umask(0o077)
    home = Path.home() / "Library/Application Support/MoneyMotion"
    if not sys.flags.isolated or Path(sys.prefix) != home / "runtime-env":
        raise SystemExit("Use installed Python in isolated mode")
    if len(sys.argv) not in (2, 3) or (len(sys.argv) == 3 and sys.argv[2] != "--check"):
        raise SystemExit("Usage: upgrade_models.py APPROVED_DIGEST [--check]")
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
