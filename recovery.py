"""Offline backup and restore into a new file only."""

import argparse
import json
import os
import secrets
import sqlite3
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

HEADER = b"MoneyMotion-SQLite-v1"


def validate(db):
    if db.execute("pragma integrity_check").fetchone() != ("ok",):
        raise ValueError("Integrity check failed")
    state = json.loads(
        db.execute("select body from household where id=1").fetchone()[0]
    )
    if db.execute("select count(*) from journal where cash+contra<>0").fetchone()[0]:
        raise ValueError("Unbalanced")
    for a in state["accounts"]:
        total = db.execute(
            "select coalesce(sum(cash),0) from journal where source=?", (a["id"],)
        ).fetchone()[0]
        if a["balance"] != a["opening"] + total:
            raise ValueError("Balance mismatch")


def write(path, data):
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
    ) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def decrypt(data, key):
    raw = AESGCM(key).decrypt(data[:12], data[12:], HEADER)
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(raw)
        validate(db)
        return db.serialize()
    finally:
        db.close()


def backup(source, target, key):
    db = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    clone = sqlite3.connect(":memory:")
    try:
        db.backup(clone)
        clone.execute("delete from sessions")
        rev, body = clone.execute("select revision,body from household").fetchone()
        s = json.loads(body)
        for k in ("invite", "bootstrap"):
            s.pop(k, None)
        clone.execute("update household set body=?", (json.dumps(s),))
        clone.commit()
        clone.execute("vacuum")
        raw = clone.serialize()
    finally:
        db.close()
        clone.close()
    nonce = secrets.token_bytes(12)
    data = nonce + AESGCM(key).encrypt(nonce, raw, HEADER)
    write(target, data)
    decrypt(target.read_bytes(), key)


def restore(source, target, key):
    write(target, decrypt(source.read_bytes(), key))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["key", "backup", "restore"])
    parser.add_argument("key", type=Path)
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("target", nargs="?", type=Path)
    args = parser.parse_args()
    if args.command == "key":
        write(args.key, AESGCM.generate_key(bit_length=256))
    else:
        (backup if args.command == "backup" else restore)(
            args.source, args.target, args.key.read_bytes()
        )
