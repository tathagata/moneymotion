"""Synthetic offline rehearsal. Never connects to an updater or live database."""

import os
import secrets
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag

import ledger as l
from recovery import backup, restore, validate


def run():
    os.environ.pop("DATABASE_URL", None)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / "original.db"
        encrypted = folder / "snapshot.enc"
        candidate = folder / "candidate.db"
        os.environ["MM_DB"] = str(source)
        l.initialize(True, "")
        key = secrets.token_bytes(32)
        backup(source, encrypted, key)
        for wrong in [True, False]:
            data = encrypted.read_bytes()
            try:
                if not wrong:
                    encrypted.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
                restore(encrypted, candidate, secrets.token_bytes(32) if wrong else key)
            except InvalidTag:
                pass
            else:
                raise AssertionError("Accepted invalid backup")
            finally:
                encrypted.write_bytes(data)
        restore(encrypted, candidate, key)
        try:
            restore(encrypted, candidate, key)
        except FileExistsError:
            pass
        else:
            raise AssertionError("Overwrote existing state")
        os.environ["MM_DB"] = str(candidate)
        l.initialize(True, "")
        with l.transaction() as sql:
            validate(sql("select 1").connection)
            assert l.dashboard(sql, l.read(sql)[1])["decision"]["action"] == 50000
        try:
            with l.transaction() as sql:
                sql("update household set body=?", "{}")
                raise RuntimeError("Interrupted migration")
        except RuntimeError:
            pass
        with l.transaction() as sql:
            validate(sql("select 1").connection)
        print(
            "Synthetic backup, tamper rejection, restore, schema restart and interrupted transaction checks passed"
        )


if __name__ == "__main__":
    run()
