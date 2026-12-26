import base64

import pytest
from test_system import client, send

import api
import ledger as l
from engine import project


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("MM_DB", str(tmp_path / "family.db"))
    monkeypatch.setattr(api, "demo", True)
    api.attempts.clear()
    l.initialize(True, "")


def add(run, s, kind, opening, items, owner="Shared", terms=None, start="2026-06-01"):
    a = l.account(s, kind, "USD", opening, start, owner, kind)
    rows = [
        [day, memo, v, k, "USD", str(i)] for i, (day, memo, v, k) in enumerate(items)
    ]
    l.confirm(
        run,
        s,
        a,
        rows,
        start,
        s["day"],
        opening + sum(r[2] for r in rows),
        terms=terms,
        created=True,
    )
    return a


def test_mixed_family(db):
    with l.transaction() as run:
        _, s = l.read(run)
        d = "2026-06-10"
        add(
            run,
            s,
            "Savings",
            100000,
            [
                (d, "Broker", -20000, "Transfer"),
                (d, "Card", -12000, "Transfer"),
                (d, "Home", -30000, "Transfer"),
                (d, "Car", -10000, "Transfer"),
            ],
        )
        card = add(
            run,
            s,
            "Credit Card",
            -30000,
            [(d, "Food", -5000, "Spend"), (d, "Paid", 12000, "Transfer")],
            "Sam",
            dict(limit=80000, payment=4000, due="2026-06-22"),
        )
        add(
            run,
            s,
            "Mortgage",
            -200000,
            [(d, "Paid", 30000, "Transfer"), (d, "Interest", -6000, "Interest")],
        )
        add(run, s, "Loan", -50000, [(d, "Paid", 10000, "Transfer")])
        add(
            run,
            s,
            "Investment",
            55000,
            [(d, "Broker", 20000, "Transfer"), (d, "Price", 1500, "Market")],
            "Alex",
        )
        result = l.dashboard(run, s)
        f = result["family"]
        assert f["owners"]["Sam"]["debt"] == 23000
        assert f["totals"] == dict(
            cash=1228000, debt=239000, investments=76500, net=1065500
        )
        assert result["overview"]["availableCredit"] == 57000
        assert len(f["links"]) == 4
        assert result["months"][0]["amounts"] == [
            1000000,
            561000,
            220000,
            84000,
            135000,
        ]
        assert f["base"][:5] == [1228000, 76500, 135000, 220000, 239000]
        assert result["overview"]["spent"] == 561000
        assert f["expected"] == 1074000
        assert len(f["estimates"]) == 1 and f["estimates"][0]["source"] == card["id"]
        s["policy"]["events"].append(
            dict(name="Other name", amount=-4000, day="2026-06-22")
        )
        assert l.dashboard(run, s)["family"]["estimates"] == []
        l.undo(run, s, s["batches"][-1]["id"])
        after = l.dashboard(run, s)
        assert after["family"]["totals"]["investments"] == 0
        assert after["decision"]["block"] == "Match outstanding transfers"


def test_recurring_and_undo(db):
    with l.transaction() as run:
        _, s = l.read(run)
        rows = [
            ("2026-0" + str(i) + "-30", "Utility", -1500, "Spend") for i in (3, 4, 5)
        ]
        rows += [
            ("2026-06-" + day, "Payroll", 20000, "Income") for day in ("02", "09", "16")
        ]
        rows += [
            ("2026-06-" + day, "Noise", v, "Spend")
            for day, v in [("02", -100), ("09", -100), ("16", -900)]
        ]
        add(run, s, "Checking", 10000, rows, "Sam", start="2026-03-01")
        d = l.dashboard(run, s)
        f = d["family"]
        assert [(r["next"], r["cadence"]) for r in f["recurring"]] == [
            ("2026-06-23", "weekly"),
            ("2026-06-30", "monthly"),
        ]
        assert f["expected"] == d["cash"] - 150000 - 1500 + 80000
        assert d["decision"]["free"] == d["cash"] - 1150000 - 1500
        assert f["base"][2] == d["months"][0]["amounts"][4] + 26667 - 1500
        s["policy"]["events"].append(
            dict(name="UTILITY", day="2026-06-29", amount=-1550)
        )
        assert len(l.dashboard(run, s)["family"]["estimates"]) == 4
        l.undo(run, s, s["batches"][-1]["id"])
        assert not l.dashboard(run, s)["family"]["recurring"]


def test_card_import(db):
    c = client()
    send(c, "login", user="Alex")
    state = send(c, "state").json()
    raw = b"""<OFX><FI><FID>Bank</FID></FI><CCACCTFROM><ACCTID>123456789</ACCTID></CCACCTFROM><CURDEF>USD</CURDEF><BANKTRANLIST><STMTTRN><DTPOSTED>20260604</DTPOSTED><NAME>Books</NAME><TRNAMT>-100</TRNAMT><FITID>1</FITID></STMTTRN></BANKTRANLIST><LEDGERBAL><BALAMT>-100</BALAMT></LEDGERBAL></OFX>"""
    data = send(
        c, "discover", state, file=base64.b64encode(raw).decode(), mapping={}
    ).json()
    assert data["info"]["kind"] == "Credit Card" and data["source"]
    data["rows"][0][3] = "Spend"
    args = dict(
        id="",
        new=dict(
            name="Card", kind="Credit Card", currency="USD", owner="Sam", opening=0
        ),
        terms=dict(limit=50000, due="2026-06-25", payment=2500),
        mapping={},
        rows=data["rows"],
        source=data["source"],
        start="2026-06-01",
        end=state["day"],
        closing=data["info"]["closing"],
        duplicates=False,
    )
    assert send(c, "confirm", state, **args).is_success
    after = send(c, "state").json()
    assert after["overview"]["availableCredit"] == 40000
    assert after["decision"]["free"] == 47500 and after["cash"] == state["cash"]
    assert send(c, "undo", after, id=after["batches"][-1]["id"]).is_success
    assert send(c, "state").json()["family"] == state["family"]


def test_projection_debt_and_investments():
    plan = dict(
        rate=0, fees=0, tax=0, inflation=0, extra=0, goal=5000, floor=0, changes=[]
    )
    r = project([1000, 5000, -100, 0, 300, [[300, 100, 0]]], plan)
    assert r["hit"] == 1 and r["years"][0] == [5700, 5700] and r["breach"] is None


def test_independent_payoffs():
    from engine import debt_schedule

    schedule = list(
        debt_schedule([5000, 0, -400, 0, 1400, [[150, 100, 10], [250, 200, 20]]])
    )
    assert schedule[:3] == [(1100, 0), (1000, 200), (1000, 330)]
    assert schedule[-1] == (1000, 330)


def test_stale_patterns_and_biweekly(db):
    with l.transaction() as run:
        _, s = l.read(run)
        rows = [
            (day, "Job", 50000, "Income")
            for day in ("2026-05-20", "2026-06-03", "2026-06-17")
        ]
        rows += [
            (day, "Expired", -1000, "Spend")
            for day in ("2026-04-01", "2026-04-08", "2026-04-15")
        ]
        a = add(run, s, "Cash", 10000, rows, start="2026-04-01")
        f = l.dashboard(run, s)["family"]
        assert [x["cadence"] for x in f["recurring"]] == ["biweekly"]
        assert [x["day"] for x in f["estimates"]] == ["2026-07-01", "2026-07-15"]
        a["stale"] = True
        assert l.dashboard(run, s)["family"]["expected"] is None


def test_explicit_payment_replaces_detected_transfer(db):
    with l.transaction() as run:
        _, s = l.read(run)
        days = ["2026-04-15", "2026-05-15", "2026-06-15"]
        add(
            run,
            s,
            "Savings",
            90000,
            [(d, "Auto", -20000, "Transfer") for d in days],
            start="2026-04-01",
        )
        loan = add(
            run,
            s,
            "Loan",
            -200000,
            [(d, "Auto", 20000, "Transfer") for d in days],
            start="2026-04-01",
        )
        f = l.dashboard(run, s)["family"]
        assert [e["amount"] for e in f["estimates"]] == [-20000]
        assert f["expected"] == 1060000
        l.confirm(
            run,
            s,
            loan,
            [],
            s["day"],
            s["day"],
            loan["balance"],
            terms=dict(payment=18000, due="2026-07-14"),
        )
        f = l.dashboard(run, s)["family"]
        assert [e["amount"] for e in f["estimates"]] == [-18000]
        l.undo(run, s, s["batches"][-1]["id"])
        assert l.dashboard(run, s)["family"]["expected"] == 1060000


def test_account_boundaries(db):
    with l.transaction() as run:
        _, s = l.read(run)
        with pytest.raises(ValueError):
            l.account(s, "Home", "USD", 5000, s["day"], kind="Mortgage")
        a = l.account(s, "Fund", "INR", 5000, "2026-06-01", kind="Investment")
        with pytest.raises(ValueError):
            l.confirm(
                run,
                s,
                a,
                [[s["day"], "Price", 500, "Income", "INR", "a"]],
                a["start"],
                s["day"],
                5500,
            )
        l.confirm(
            run,
            s,
            a,
            [[s["day"], "Price", 500, "Market", "INR", "a"]],
            a["start"],
            s["day"],
            5500,
        )
        assert l.dashboard(run, s)["family"]["totals"] is None
        s.update(fx=12000, fxDate=s["day"])
        d = l.dashboard(run, s)
        assert d["family"]["totals"]["investments"] == 66
        assert d["cash"] == 1200000 and d["months"][0]["amounts"][0] == 1000000
