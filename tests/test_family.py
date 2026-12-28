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


def test_holdings_end_to_end(db):
    c = client()
    send(c, "login", user="Alex")
    s = send(c, "state").json()
    raw = b"""category,currency,institution,account_id,account_name,owner,kind,start,end,opening,closing,symbol,quantity,price,cost_basis
Holding,USD,Test,ABC123,Broker,Sam,Investment,2026-06-01,2026-06-18,130,130,FUND,1.25,100,90
Holding,USD,Test,ABC123,Broker,Sam,Investment,2026-06-01,2026-06-18,130,130,CASH,5,1,"""
    data = send(
        c, "discover", s, file=base64.b64encode(raw).decode(), mapping={}
    ).json()
    assert data["rows"] == [] and data["currency"] == "USD"
    info = data["info"]
    args = dict(
        id="",
        new=dict(
            name="Broker", kind="Investment", owner="Sam", currency="USD", opening=13000
        ),
        holdings=info["holdings"],
        rows=[],
        terms={},
        source=data["source"],
        mapping={},
        duplicates=False,
        start=info["start"],
        end=info["end"],
        closing=13000,
    )
    preview = send(c, "inspect", s, **args).json()
    assert preview["holdings"][0]["value"] == 12500
    assert send(c, "state").json() == s
    # Recheck the raw position inputs even if the client sends a forged value.
    info["holdings"][0].update(price="110", value=12500)
    assert not send(c, "confirm", s, **args).is_success
    assert send(c, "state").json() == s
    info["holdings"][0]["price"] = "100"
    args["id"] = send(c, "confirm", s, **args).json()["id"]
    current = send(c, "state").json()
    assert current["family"]["base"][1] == 13000 and current["cash"] == s["cash"]
    assert current["family"]["owners"]["Sam"]["investments"] == 13000
    assert current["accounts"][-1]["holdings"][0]["basis"] == 9000
    args.update(
        holdings=[dict(symbol="SECOND", quantity="2.5", price="60")],
        closing=15000,
        rows=[[s["day"], "Market", 2000, "Market", "USD", "change"]],
    )
    assert send(c, "confirm", current, **args).is_success
    updated = send(c, "state").json()
    assert updated["family"]["totals"]["net"] == s["cash"] + 15000
    assert updated["family"]["base"][1] == 15000
    assert [x["symbol"] for x in updated["accounts"][-1]["holdings"]] == ["SECOND"]
    assert send(c, "undo", updated, id=updated["batches"][-1]["id"]).is_success
    restored = send(c, "state").json()
    assert restored["accounts"] == current["accounts"]
    assert restored["family"] == current["family"]


def test_fixed_installments(db):
    from engine import debt_schedule

    with l.transaction() as run:
        _, s = l.read(run)
        loan = add(
            run,
            s,
            "Mortgage",
            -100000,
            [],
            terms=dict(apr="12", months=2, due="2026-06-30", payment=51000),
        )
        assert loan["schedule"] == [
            dict(
                day="2026-06-30",
                payment=51000,
                principal=50000,
                interest=1000,
                balance=50000,
            ),
            dict(
                day="2026-07-30",
                payment=50500,
                principal=50000,
                interest=500,
                balance=0,
            ),
        ]
        f = l.dashboard(run, s)["family"]
        assert f["expected"] == 999000
        assert list(debt_schedule(f["base"]))[:3] == [
            (50000, -51000),
            (0, -50500),
            (0, 0),
        ]
        plan = dict(
            rate=0, fees=0, tax=0, inflation=0, extra=0, goal=0, floor=0, changes=[]
        )
        assert project(f["base"], plan)["years"][0][0] == 5898500
        s["day"] = "2026-06-30"
        l.confirm(
            run,
            s,
            loan,
            [
                [s["day"], "Payment", 61000, "Transfer", "USD", "1"],
                [s["day"], "Interest", -1000, "Interest", "USD", "2"],
            ],
            "2026-06-19",
            s["day"],
            -40000,
        )
        assert loan["schedule"] == [
            dict(
                day="2026-07-30",
                interest=400,
                principal=40000,
                balance=0,
                payment=40400,
            )
        ]
        l.undo(run, s, s["batches"][-1]["id"])
        assert loan["balance"] == -100000 and len(loan["schedule"]) == 2


def test_contract_replaces_observed_loan(db):
    with l.transaction() as run:
        _, s = l.read(run)
        day = "2026-06-09"
        add(run, s, "Savings", 100000, [(day, "Payment", -30000, "Transfer")])
        add(
            run,
            s,
            "Loan",
            -120000,
            [
                (day, "Payment", 30000, "Transfer"),
                (day, "Interest", -10000, "Interest"),
            ],
            terms=dict(apr="0", months=4, due="2026-07-09"),
        )
        d = l.dashboard(run, s)
        base = d["family"]["base"]
        assert base[2] == 200000 and base[5] == []
        assert base[6] == [[25000, 25000]] * 4
        assert d["family"]["expected"] == 1095000
        assert d["months"][0]["amounts"][4] == 170000


def test_lender_import(db):
    c = client()
    send(c, "login", user="Alex")
    s = send(c, "state").json()
    raw = b"""date,category,amount,currency,institution,account_id,kind,opening,closing,start,end,principal,interest
2026-06-20,Installment,10,USD,Test,LOAN01,Loan,-100,-100,2026-06-01,2026-06-18,0,10
2026-07-01,Installment,105,USD,Test,LOAN01,Loan,-100,-100,2026-06-01,2026-06-18,100,5"""
    data = send(
        c, "discover", s, file=base64.b64encode(raw).decode(), mapping={}
    ).json()
    info = data["info"]
    args = dict(
        id="",
        new=dict(name="Car", kind="Loan", owner="Alex", currency="USD", opening=-10000),
        installments=info["installments"],
        rows=data["rows"],
        source=data["source"],
        mapping={},
        duplicates=False,
        start=info["start"],
        end=info["end"],
        closing=-10000,
    )
    assert send(c, "confirm", s, **args).is_success
    after = send(c, "state").json()
    f = after["family"]
    assert f["base"][6] == [[11500, 10000]]
    assert f["expected"] == 1038500
    assert after["months"] == s["months"] and after["cash"] == s["cash"]
    assert len(f["estimates"]) == 2
    assert send(c, "undo", after, id=after["batches"][-1]["id"]).is_success
    assert send(c, "state").json()["family"] == s["family"]


def test_instrument_validation():
    from instruments import fixed_table, holdings, lender_table

    end = "2028-01-01"
    _, rows = fixed_table(dict(due="2028-01-31", apr="0", months=3), 10000, end)
    assert [x["day"] for x in rows] == ["2028-01-31", "2028-02-29", "2028-03-31"]
    assert [x["payment"] for x in rows] == [3333, 3333, 3334]
    with pytest.raises(ValueError):
        fixed_table(dict(due="2028-01-31", apr="12", months=3, payment=100), 10000, end)
    with pytest.raises(ValueError):
        lender_table(rows[:-1], 10000, end)
    with pytest.raises(ValueError):
        lender_table(rows[::-1], 10000, end)
    with pytest.raises(ValueError):
        holdings(
            [
                dict(symbol="abc", quantity="1", price="2"),
                dict(symbol="ABC", quantity="1", price="2"),
            ],
            400,
        )
    assert (
        holdings([dict(symbol="XYZ", quantity="0.5", price="0.01")], 1)[0]["value"] == 1
    )


def test_cross_account_positions_and_fx(db):
    with l.transaction() as run:
        _, s = l.read(run)
        for owner, currency in [("Alex", "USD"), ("Sam", "USD"), ("Shared", "INR")]:
            a = l.account(s, owner, currency, 5000, "2026-06-01", owner, "Investment")
            l.confirm(
                run,
                s,
                a,
                [],
                a["start"],
                s["day"],
                5000,
                positions=[
                    dict(symbol="Demo", quantity="1.25", price="40", basis=3000)
                ],
            )
        s.update(fx=12000, fxDate=s["day"])
        f = l.dashboard(run, s)["family"]
        assert f["totals"]["investments"] == 10060
        assert len(f["combined"]) == 1
        combined = f["combined"][0]
        assert (
            combined["value"] == 10000
            and combined["quantity"] == "2.50"
            and combined["basis"] == 6000
        )
        loan = l.account(s, "Auto", "INR", -10000, "2026-06-01", kind="Loan")
        l.confirm(
            run,
            s,
            loan,
            [],
            loan["start"],
            s["day"],
            -10000,
            terms=dict(apr="0", months=3, due="2026-07-01"),
        )
        f = l.dashboard(run, s)["family"]
        assert sum(x[1] for x in f["base"][6]) == f["totals"]["debt"] == 120


def test_contract_change_refreshes_saved_comparison(db):
    c = client()
    send(c, "login", user="Alex")
    s = send(c, "state").json()
    args = dict(
        id="",
        new=dict(
            name="Loan", kind="Loan", owner="Shared", currency="USD", opening=-100000
        ),
        terms=dict(apr="0", months=12, due="2026-07-01"),
        mapping={},
        rows=[],
        duplicates=False,
        start="2026-06-01",
        end=s["day"],
        closing=-100000,
    )
    args["id"] = send(c, "confirm", s, **args).json()["id"]
    state = send(c, "state").json()
    plan = dict(
        name="Compare",
        rate=0,
        fees=0,
        tax=0,
        inflation=0,
        extra=0,
        goal=0,
        floor=0,
        changes=[],
        vol=0,
    )
    assert send(c, "plan", state, plan=plan).is_success
    saved = send(c, "state").json()
    args["terms"]["apr"] = "12"
    assert send(c, "confirm", saved, **args).is_success
    revised = send(c, "state").json()
    comparison = revised["plans"][0]
    assert (
        comparison["live"]["result"]["years"][0][0]
        < comparison["result"]["years"][0][0]
    )
    assert revised["family"]["expected"] < saved["family"]["expected"]
    assert send(c, "undo", revised, id=revised["batches"][-1]["id"]).is_success
    restored = send(c, "state").json()
    assert restored["plans"] == saved["plans"] and restored["family"] == saved["family"]


def test_rates_in_basis_points():
    from decimal import Decimal

    from engine import growth, simulate, solve

    plan = dict(
        rate=500,
        fees=0,
        tax=0,
        inflation=0,
        extra=0,
        goal=11000,
        floor=0,
        changes=[],
        vol=0,
    )
    assert growth(1200, plan) == Decimal("1.01")
    assert growth(1300, dict(plan, fees=100, tax=50)) == Decimal("1.005")
    legacy = project([0, 10000, 0, 0], plan)
    assert 10509 <= legacy["years"][0][0] <= 10514
    base = [0, 20000, 0, 0, 0, [], [], [[10000, 1200], [10000, 0]]]
    result = project(base, plan, breakdown=True)
    assert result["positions"][0] == [11268, 10000]
    assert [sum(x) for x in result["positions"]] == [y[0] for y in result["years"]]
    assert simulate(base, plan)["bands"] == [result["years"][-1][0]] * 3
    assert solve(base, dict(plan, goal=25000))["required"] == 0
    assert (
        project([0, 10000, 0, 0, 0, [], [], [[10000, None]]], plan)["years"][0][0]
        == 10512
    )


def test_lot_sales_undo_and_validation(db):
    with l.transaction() as run:
        _, s = l.read(run)
        a = l.account(s, "Fund", "USD", 30000, "2026-06-01", kind="Investment")
        lot = dict(
            symbol="Demo",
            price="100",
            quantity="3",
            basis=20000,
            lot="l1",
            acquired="2026-04-09",
            rate=500,
        )
        l.confirm(run, s, a, [], a["start"], "2026-06-17", 30000, positions=[lot])
        sale = dict(
            symbol="DEMO", lot="l1", quantity="1", day=s["day"], id="s1", proceeds=10000
        )
        positions = [
            dict(lot, quantity="2", basis=13333),
            dict(symbol="CASH", quantity="100", price="1"),
        ]

        def sell(sales, items=positions):
            l.confirm(
                run, s, a, [], s["day"], s["day"], 30000, positions=items, sales=sales
            )

        for field, value in [
            ("quantity", "4"),
            ("lot", "missing"),
            ("proceeds", -1),
            ("day", "2026-06-17"),
        ]:
            with pytest.raises(ValueError):
                sell([{**sale, field: value}])
        with pytest.raises(ValueError):
            sell([sale], [dict(positions[0], basis=13334), positions[1]])
        sell([sale])
        assert s["batches"][-1]["sales"][0]["gain"] == 3333
        assert a["holdings"][0]["lots"][0]["basis"] == 13333
        with pytest.raises(ValueError, match="Repeated sale"):
            sell([sale])
        sell(
            [dict(sale, quantity="2", id="s2", proceeds=20000)],
            [dict(symbol="CASH", price="1", quantity="300")],
        )
        assert s["batches"][-1]["sales"][0]["gain"] == 6667
        for batch in reversed(s["batches"][-2:]):
            l.undo(run, s, batch["id"])
        assert a["holdings"][0]["quantity"] == "3"
        sell([sale])
        assert sum(len(b["sales"]) for b in s["batches"] if not b["undone"]) == 1


def test_quotes_and_portfolio_repricing(db, monkeypatch):
    from types import SimpleNamespace

    import market

    now = 1798135140
    monkeypatch.setattr(market, "time", SimpleNamespace(time=lambda: now))
    monkeypatch.setenv("TWELVE_DATA_API_KEY", "private-test-key")
    monkeypatch.setattr(market, "_cache", {})
    monkeypatch.setattr(market, "_attempt", {})
    calls = []

    def response(symbols):
        calls.append(symbols)
        return {
            "DEMO:NYSE": dict(
                currency="USD",
                symbol="DEMO",
                exchange="NYSE",
                close="120.50",
                last_quote_at=now,
            )
        }

    monkeypatch.setattr(market, "request", response)
    c = client()
    send(c, "login", user="Alex")
    s = send(c, "state").json()
    args = dict(
        id="",
        new=dict(
            name="Fund", kind="Investment", owner="Sam", currency="USD", opening=20000
        ),
        holdings=[
            dict(
                symbol="DEMO",
                price="100",
                quantity="2",
                basis=19000,
                lot="first",
                acquired="2026-06-01",
            )
        ],
        rows=[],
        mapping={},
        duplicates=False,
        start="2026-06-01",
        end=s["day"],
        closing=20000,
    )
    aid = send(c, "confirm", s, **args).json()["id"]
    before = send(c, "state").json()
    send(c, "refreshQuotes", before)
    assert not calls
    assert not send(
        c,
        "holdingSettings",
        before,
        id=aid,
        symbol="DEMO",
        quote="https://example.org",
        rate=None,
    ).is_success
    assert send(
        c,
        "holdingSettings",
        before,
        id=aid,
        symbol="DEMO",
        quote="DEMO:NYSE",
        rate=1200,
    ).is_success
    current = send(c, "state").json()
    assert not send(c, "refreshQuotes", before).is_success and not calls
    response = send(c, "refreshQuotes", current)
    assert "private-test-key" not in response.text
    after = response.json()
    assert calls == [["DEMO:NYSE"]]
    assert after["rev"] == current["rev"] and after["accounts"] == before["accounts"]
    assert after["cash"] == s["cash"] and after["months"] == s["months"]
    f = after["family"]
    assert f["base"][1] == 24100 and f["base"][7] == [[24100, 1200]]
    assert (
        f["totals"]["net"] == s["cash"] + 24100
        and f["owners"]["Sam"]["investments"] == 24100
    )
    lot = f["pricing"]["portfolio"][aid]["holdings"][0]["lots"][0]
    assert lot["value"] == 24100 and lot["basis"] == 19000
    send(c, "refreshQuotes", current)
    assert len(calls) == 1
    monkeypatch.setattr(market, "request", lambda symbols: {})
    now += 301
    cached = send(c, "refreshQuotes", current).json()["family"]
    assert (
        cached["pricing"]["portfolio"][aid]["holdings"][0]["status"] == "Cached quote"
    )
    now += 601
    assert send(c, "refreshQuotes", current).json()["family"]["base"][1] == 20000
    assert send(
        c, "holdingSettings", current, id=aid, symbol="DEMO", quote="", rate=None
    ).is_success
    assert not send(c, "state").json()["family"]["pricing"]["enabled"]


def test_quote_validation():
    from market import validate

    now = 1798135140
    q = dict(symbol="A", currency="USD", close="12", last_quote_at=now)
    for change in (
        dict(symbol="B"),
        dict(currency="EUR"),
        dict(close="NaN"),
        dict(close="-1"),
        dict(last_quote_at=now + 999),
        dict(last_quote_at=now - 86400 * 5),
    ):
        assert validate("A", {**q, **change}, now) is None
    assert validate("A:NSE", q, now) is None
