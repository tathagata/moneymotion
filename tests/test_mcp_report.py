import json

import pytest

import ledger
import mcp_report as bridge


@pytest.fixture
def demo(tmp_path, monkeypatch):
    db = tmp_path.resolve() / "test.db"
    monkeypatch.setattr(bridge, "DB", db)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("MM_DB", str(db))
    ledger.initialize(True, "")
    return db


def test_read_only(demo, monkeypatch):
    before = demo.read_bytes()
    monkeypatch.setenv("MM_DB", "invalid")
    monkeypatch.setenv("DATABASE_URL", "invalid")
    assert bridge.report("allocation")["values"]["residual"] == 200000
    assert bridge.report("reserve")["values"]["contribution"] == 50000
    assert bridge.report("budget")["values"]["remaining"] == 250000
    assert before == demo.read_bytes()


def test_fail_closed(demo, monkeypatch):
    with ledger.transaction() as run:
        rev, s = ledger.read(run)
        s["accounts"][0].update(name="SECRET", stale=True)
        ledger.save(run, rev, s)
    for view in ("reserve", "budget", "allocation"):
        data = bridge.report(view)
        assert data["status"] == "withheld" and not data["values"]
        assert "SECRET" not in json.dumps(data)
    with ledger.transaction() as run:
        rev, s = ledger.read(run)
        s["demo"] = False
        ledger.save(run, rev, s)
    with pytest.raises(ValueError):
        bridge.report("reserve")
    link = demo.with_suffix(".link")
    link.symlink_to(demo)
    monkeypatch.setattr(bridge, "DB", link)
    with pytest.raises(ValueError):
        bridge.report("reserve")
