import base64

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

import api
import ledger as l
from engine import allocation, project, simulate
from parser import parse


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("MM_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr(api, "demo", True)
    api.attempts.clear()
    l.initialize(True, "")
    return tmp_path


def test_acceptance(db):
    with l.transaction() as run:
        _, s = l.read(run)
        d = l.dashboard(run, s)
        m = d["months"][0]
        assert m["amounts"] == [1000000, 550000, 200000, 50000, 200000]
        assert m["shares"] == [55, 20, 5, 20]
        assert [d["decision"][k] for k in ["action", "gap", "low"]] == [
            50000,
            50000,
            1000000,
        ]
        s["policy"]["events"][0]["amount"] -= 80000
        d = l.dashboard(run, s)["decision"]
        assert d["action"] == 0 and d["free"] == -30000
        s["accounts"][0]["stale"] = True
        assert "block" in l.dashboard(run, s)["decision"]


def test_retry(db):
    with l.transaction() as run:
        _, s = l.read(run)
        a = s["accounts"][0]
        rows = parse(l.demo_csv(), {})
        with pytest.raises(ValueError):
            l.confirm(run, s, a, rows, a["start"], s["day"], 1400000, True)
        l.undo(run, s, s["batches"][0]["id"])
        assert run("select sum(cash) from journal").fetchone()[0] == 0
        l.confirm(run, s, a, rows, a["start"], s["day"], 1200000)
        assert (
            run("select count(*) from journal where cash+contra<>0").fetchone()[0] == 0
        )
        assert l.dashboard(run, s)["decision"]["action"] == 50000


def test_inr(db):
    with l.transaction() as run:
        _, s = l.read(run)
        a = l.account(s, "R", "INR", 100000, s["day"])
        l.confirm(run, s, a, [], s["day"], s["day"], 100000)
        assert l.dashboard(run, s)["cash"] is None
        s.update(fx=12000, fxDate=s["day"])
        assert l.dashboard(run, s)["cash"] == 1201200


@given(st.lists(st.integers(-1000000, 1000000), min_size=4, max_size=4))
def test_property(vals):
    m = allocation(dict(zip(["Income", "Spend", "Invest", "Principal"], vals)))
    assert sum(m["amounts"][1:]) == vals[0]
    assert bool(m["shares"]) == (vals[0] > 0)


@pytest.mark.parametrize(
    "data",
    [
        b"date,amount\n12/11/2026,5",
        b"date,amount\n2026-01-01,5.999",
        b"<bad>",
        b'<!DOCTYPE r [<!ENTITY e "x">]><r>&e;</r>',
    ],
)
def test_invalid(data):
    with pytest.raises(Exception):
        parse(data, {})


def test_xml():
    assert (
        parse(
            b"<OFX><CURDEF>USD</CURDEF><STMTTRN><DTPOSTED>20260401</DTPOSTED><NAME>A</NAME><TRNAMT>-1.20</TRNAMT><FITID>4</FITID></STMTTRN></OFX>",
            {},
        )[0][2]
        == -120
    )


def test_projection():
    p = dict(
        rate=0,
        fees=0,
        tax=0,
        extra=100,
        floor=0,
        goal=300,
        inflation=0,
        changes=[],
        vol=0,
    )
    base = [200, 0, 0, 0]
    d = project(base, p)
    assert d["hit"] == 3 and d["breach"] == 3 and d["years"][0] == [200, 200]
    assert project(base, p, [0, -1] + [0] * 238)["years"][0][0] == 100
    assert simulate(base, p) == simulate(base, p)


def client():
    return TestClient(api.app, base_url=api.origin, headers={"origin": api.origin})


def send(c, op, state=None, **kw):
    state = state or {}
    return c.post(
        "/api",
        json=dict(op=op, rev=state.get("rev"), **kw),
        headers={"x-csrf": state.get("csrf", "")},
    )


def test_partners(db):
    a, b = client(), client()
    for c, u in [(a, "Alex"), (b, "Sam")]:
        assert send(c, "login", user=u).is_success
    x = send(a, "state").json()
    y = send(b, "state").json()
    assert not send(b, "stale", x, id=x["accounts"][0]["id"]).is_success
    assert send(a, "propose", x, policy=x["policy"]).is_success
    assert not send(b, "vote", y, vote="Accept").is_success
    assert send(b, "vote", send(b, "state").json(), vote="Accept").is_success
    assert send(a, "state").json()["version"] == 2


def test_private(db, monkeypatch):
    monkeypatch.setenv("MM_DB", str(db / "private.db"))
    monkeypatch.setattr(api, "demo", False)
    l.initialize(False, api.today(), [api.hashkey("first"), api.now() + 10])
    a = client()
    password = "invented passphrase only"
    assert not send(a, "login", user="Alex").is_success
    assert send(a, "login", user="Owner", token="first", password=password).is_success
    x = send(a, "state").json()
    assert not x["accounts"] and "members" not in x
    assert not send(a, "export", x, password="bad").is_success
    t = send(a, "invite", x, password=password).json()["token"]
    b = client()
    assert send(b, "login", user="Partner", token=t, password=password).is_success
    assert send(a, "logout", x).is_success and send(a, "state").status_code == 401
    monkeypatch.setenv("MM_DB", str(db / "test.db"))
    monkeypatch.setattr(api, "demo", True)
    assert send(b, "state").status_code == 401


def test_boundary(db):
    c = client()
    assert (
        c.post(
            "/api", json={}, headers={"origin": "https://example.invalid"}
        ).status_code
        == 403
    )
    assert c.get("/", headers={"host": "invalid"}).status_code == 403
    assert send(c, "state").status_code == 401
    send(c, "login", user="Alex")
    s = send(c, "state").json()
    r = send(
        c,
        "preview",
        s,
        id=s["accounts"][0]["id"],
        mapping={},
        file=base64.b64encode(b"CANARY-7237\nmalformed").decode(),
        start=s["day"],
        end=s["day"],
        closing=0,
    )
    assert r.status_code == 400 and "CANARY" not in r.text
    assert "no-store" in r.headers["cache-control"]


def test_reverse_solver():
    from engine import solve

    p = dict(
        rate=0,
        fees=0,
        tax=0,
        extra=100,
        floor=100,
        goal=24000,
        inflation=0,
        changes=[],
        vol=0,
    )
    assert solve([500, 0, 100, 0], p) == dict(required=100, purchase=400)
    assert solve([500, 0, 0, 0], p)["required"] is None


def test_limits_and_timing(db):
    with l.transaction() as run:
        _, s = l.read(run)
        s["policy"]["room"] = 12
        assert l.dashboard(run, s)["decision"]["action"] == 12
        s["policy"]["events"] += [
            dict(day="2026-07-01", amount=40000),
            dict(day="2026-06-20", amount=-90000),
        ]
        assert l.dashboard(run, s)["decision"]["free"] == -40000
        s["policy"]["asof"] = "2026-06-17"
        assert "block" in l.dashboard(run, s)["decision"]


def test_calendar_and_credit(db):
    with l.transaction() as run:
        _, s = l.read(run)
        d = l.dashboard(run, s)
        assert sum(d["calendar"]["days"]) == d["months"][0]["amounts"][1] == 550000
        assert d["calendar"]["days"][1] == 320000
        o = d["overview"]
        assert (o["cash"], o["free"], o["availableCredit"], o["owed"]) == (
            1200000,
            50000,
            1140000,
            360000,
        )
        assert (o["remaining"], o["flexible"], o["discretionary"]) == (
            250000,
            100000,
            50000,
        )
        s["credit"]["owed"] = 1700000
        assert l.dashboard(run, s)["overview"]["availableCredit"] == 0
        s["credit"]["day"] = "2026-06-17"
        s["policy"]["budget"] = 650000
        o = l.dashboard(run, s)["overview"]
        assert o["free"] == 50000 and o["availableCredit"] is None
        assert o["flexible"] == -50000 and o["discretionary"] == 0
        s["accounts"][0]["stale"] = True
        o = l.dashboard(run, s)["overview"]
        assert o["remaining"] is None and o["discretionary"] is None


def test_preview_read_only(db):
    c = client()
    send(c, "login", user="Alex")
    state = send(c, "state").json()
    p = dict(
        name="cut",
        rate=0,
        fees=0,
        tax=0,
        inflation=0,
        extra=0,
        goal=0,
        vol=0,
        floor=1000000,
        changes=[dict(start=1, end=240, amount=20000)],
    )
    j = send(c, "model", state, plan=p).json()
    assert j["result"]["years"][1][0] - j["baseline"]["years"][1][0] == 1200000
    after = send(c, "state").json()
    assert after["rev"] == state["rev"] and not after["plans"]
    assert send(c, "credit", state, limit=800000, owed=200000).is_success
    assert send(c, "state").json()["overview"]["availableCredit"] == 600000
    assert not send(c, "credit", state, limit=1200000, owed=0).is_success


def test_demo_upgrade(db):
    with l.transaction() as run:
        rev, s = l.read(run)
        run("delete from journal")
        a = s["accounts"][0]
        a.update(through="", balance=1000000, stale=True)
        s["batches"] = []
        del s["credit"]
        l.confirm(run, s, a, parse(l.legacy_csv(), {}), a["start"], s["day"], 1200000)
        l.save(run, rev, s)
    l.initialize(True, "")
    l.initialize(True, "")
    with l.transaction() as run:
        _, s = l.read(run)
        assert (
            len(s["batches"]) == 2
            and l.dashboard(run, s)["overview"]["spent"] == 550000
        )


def test_account_lifetime(db):
    with l.transaction() as run:
        _, s = l.read(run)
        day = s["day"]
        a = l.account(s, "Vacation", "USD", 2000, "2026-06-12", "Sam")
        l.confirm(run, s, a, [], a["start"], day, 2000)
        assert l.dashboard(run, s)["decision"]["block"] == "Reconcile full month"
        earlier = [["2026-06-10", "Deposit", 2000, "Income", "USD", "a"]]
        with pytest.raises(ValueError):
            l.confirm(run, s, a, earlier, "2026-06-10", "2026-06-10", 2000)
        with pytest.raises(ValueError):
            l.confirm(run, s, a, earlier, "2026-06-10", "2026-06-11", 1000)
        l.confirm(run, s, a, earlier, "2026-06-10", "2026-06-11", 2000, opened=True)
        d = l.dashboard(run, s)
        assert d["cash"] == 1202000 and d["decision"]["action"] == 52000
        assert a["through"] == day and a["opening"] == 0
        l.undo(run, s, s["batches"][-1]["id"])
        assert a["start"] == "2026-06-12" and not a.get("opened")
        assert not l.dashboard(run, s)["calendar"]["covered"]


def test_closure_keeps_history(db):
    with l.transaction() as run:
        _, s = l.read(run)
        a = l.account(s, "Old", "USD", 1000, "2026-06-02")
        with pytest.raises(ValueError):
            l.confirm(run, s, a, [], a["start"], "2026-06-03", 1000, closed=True)
        rows = [["2026-06-03", "Farewell", -1000, "Spend", "USD", "last"]]
        l.confirm(
            run, s, a, rows, a["start"], "2026-06-03", 0, opened=True, closed=True
        )
        d = l.dashboard(run, s)
        assert d["overview"]["spent"] == 551000 and d["cash"] == 1200000
        assert "block" not in d["decision"]
        with pytest.raises(ValueError):
            l.confirm(run, s, a, [], "2026-06-04", s["day"], 0)
        l.undo(run, s, s["batches"][-1]["id"])
        assert not a.get("closed") and a["balance"] == 1000


def test_discovery_atomic(db):
    c = client()
    send(c, "login", user="Alex")
    s = send(c, "state").json()

    def discover(state, number):
        raw = f"""<OFX><CURDEF>USD</CURDEF><BANKACCTFROM><BANKID>Example</BANKID><ACCTID>{number}</ACCTID><ACCTTYPE>SAVINGS</ACCTTYPE></BANKACCTFROM>
        <BANKTRANLIST><DTSTART>20260610</DTSTART><DTEND>20260618</DTEND>
        <STMTTRN><DTPOSTED>20260611</DTPOSTED><NAME>A</NAME><TRNAMT>10</TRNAMT><FITID>42</FITID></STMTTRN></BANKTRANLIST><LEDGERBAL><BALAMT>10</BALAMT></LEDGERBAL></OFX>"""
        return send(
            c,
            "discover",
            state,
            file=base64.b64encode(raw.encode()).decode(),
            mapping={},
        ).json()

    assert not discover(s, "****1234")["source"]
    data = discover(s, "987654321")
    assert data["source"] and "987654321" not in str(data)
    info = data["info"]
    data["rows"][0][3] = "Income"
    args = dict(
        id="",
        mapping={},
        new=dict(
            name="Trip", currency="USD", owner="Sam", opening=0, kind=info["kind"]
        ),
        rows=data["rows"],
        start=info["start"],
        end=info["end"],
        closing=0,
        duplicates=False,
        source=data["source"],
        opened=True,
    )
    assert send(c, "inspect", s, **args).is_success
    assert not send(c, "confirm", s, **args).is_success
    assert send(c, "state").json() == s
    args["closing"] = info["closing"]
    result = send(c, "confirm", s, **args).json()
    after = send(c, "state").json()
    assert (
        after["cash"] == 1201000
        and discover(after, "987654321")["match"] == result["id"]
    )
    assert not send(c, "confirm", after, **args).is_success
    assert send(c, "undo", after, id=after["batches"][-1]["id"]).is_success
    restored = send(c, "state").json()
    assert (
        restored["accounts"] == s["accounts"] and restored["decision"] == s["decision"]
    )


def test_mixed_sources():
    with pytest.raises(ValueError):
        parse(
            b"date,description,amount,category,currency,id,institution,account_id\n2026-06-01,A,1,Spend,USD,1,Bank,111111\n2026-06-02,B,2,Spend,USD,2,Bank,222222",
            {},
        )
