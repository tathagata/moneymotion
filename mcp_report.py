"""Read the native synthetic ledger in a single SQLite snapshot."""

import json
import sqlite3
import sys
from contextlib import closing
from datetime import date
from pathlib import Path

import ledger

ROOT = Path(__file__).resolve().parent
DB = ROOT / ".state/demo/ledger.db"


def report(view):
    if DB.resolve(strict=True) != DB:
        raise ValueError()
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.execute("pragma trusted_schema=off")
        db.execute("pragma query_only=on")
        db.execute("begin")

        def run(query, *args):
            return db.execute(query, args)

        revision, state = ledger.read(run)
        if state["demo"] is not True:
            raise ValueError()
        day = date.fromisoformat(state["day"]).isoformat()
        result = dict(
            asOf=day, revision=revision, view=view, unit="USD cents", demo=True
        )
        dashboard = ledger.dashboard(run, state)
        decision = dashboard["decision"]
        if "block" in decision:
            # Block messages may contain arbitrary account names.
            return dict(**result, status="withheld", values={})
        if view == "budget":
            overview = dashboard["overview"]
            values = {
                k: overview[k]
                for k in ("budget", "spent", "remaining", "bills", "discretionary")
            }
        elif view == "allocation":
            keys = ("income", "spending", "invested", "principal", "residual")
            values = dict(zip(keys, dashboard["months"][0]["amounts"], strict=True))
        elif view == "reserve":
            values = dict(
                cash=dashboard["cash"],
                free=decision["free"],
                contribution=decision["action"],
                lowAfter=decision["low"],
            )
            result.update(until=decision["until"], constraint=decision["constraint"])
        else:
            raise ValueError()
        return dict(**result, status="ready", values=values)


if __name__ == "__main__":
    print(json.dumps(report(sys.argv[1])))
