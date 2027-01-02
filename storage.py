"""The installed Mac service uses a locked, existing SQLite ledger only."""

import fcntl
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = 1
APP_ID = 0x4D4D3031


def header(db):
    return (
        db.execute("pragma application_id").fetchone()[0],
        db.execute("pragma user_version").fetchone()[0],
    )


def verify_schema(db):
    if header(db) != (APP_ID, SCHEMA):
        raise ValueError("Ledger identity or schema mismatch")
    stored = db.execute("select sql from sqlite_master where type='trigger'").fetchall()
    if len(stored) != 2:
        raise ValueError("Missing ledger protections")


def migrate(db):
    # One atomic version transition. Future versions need an explicit tested transition.
    db.execute("begin exclusive")
    try:
        if header(db) == (0, 0):
            if (
                json.loads(
                    db.execute("select body from household where id=1").fetchone()[0]
                )["demo"]
                is not False
            ):
                raise ValueError("Only private ledgers may be activated")
            for action in ("update", "delete"):
                db.execute(f"""create trigger immutable_{action} before {action} on journal
                   begin select raise(abort,'Reverse entries to correct them'); end""")
            db.execute(f"pragma application_id={APP_ID}")
            db.execute(f"pragma user_version={SCHEMA}")
        verify_schema(db)
        db.commit()
    finally:
        db.rollback()


def connect(path, *, readonly=False):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size < 512:
        raise ValueError("Existing database required")
    db = sqlite3.connect(
        path.resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw"),
        uri=True,
        timeout=15,
    )
    db.execute("pragma trusted_schema=off")
    db.execute("pragma temp_store=memory")
    db.execute("pragma foreign_keys=on")
    db.execute("pragma synchronous=FULL")
    db.execute("pragma fullfsync=on")
    if db.execute("pragma journal_mode").fetchone()[0] != "delete":
        db.close()
        raise ValueError("Unexpected SQLite journal mode")
    return db


@contextmanager
def fence(root):
    fd = os.open(root / "writer.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)
