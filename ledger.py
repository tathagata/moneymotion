import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import family
import instruments
import lots
import market
from engine import allocation, check, decide, period, rounded
from parser import parse

ROOT = Path(__file__).parent


def uid():
    return uuid.uuid4().hex


@contextmanager
def transaction():
    pg = os.getenv("DATABASE_URL")
    if os.getenv("MM_INSTALLED"):
        import storage

        if pg:
            raise ValueError("Private server cannot connect to external database")
        db = storage.connect(os.environ["MM_DB"])
        storage.verify_schema(db)
        db.execute("begin immediate")
    elif pg:
        import psycopg

        db = psycopg.connect(pg)
        db.execute("select pg_advisory_xact_lock(110512)")
    else:
        db = sqlite3.connect(os.environ["MM_DB"], timeout=10)
        db.execute("begin immediate")

    def run(q, *params):
        return db.execute(q.replace("?", "%s") if pg else q, params)

    try:
        yield run
        db.commit()
    finally:
        db.close()


def empty(day):
    return dict(
        day=day,
        accounts=[],
        batches=[],
        policy=None,
        version=0,
        fx=0,
        fxDate="",
        plans=[],
        notes=[],
        proposal=None,
        members={},
        review={},
    )


def account(s, name, currency, opening, start, owner="Shared", kind="Checking"):
    check(
        currency in ["USD", "INR"]
        and isinstance(name, str)
        and 0 < len(name) <= 50
        and type(opening) is int
        and abs(opening) < 10**12
        and sum(not x.get("closed") for x in s["accounts"]) < 100
        and owner in ["Shared", "Alex", "Sam", "Owner", "Partner"]
        and kind in family.TYPES
    )
    check(
        kind not in family.DEBT or opening <= 0,
        "Enter balances owed as negative numbers",
    )
    check(
        kind != family.INVESTMENT or opening >= 0,
        "Investment value must be nonnegative",
    )
    check(str(date.fromisoformat(start)) == start <= s["day"])
    a = dict(
        id=uid(),
        name=name,
        currency=currency,
        opening=opening,
        start=start,
        through="",
        balance=opening,
        stale=True,
        gap=False,
        owner=owner,
        kind=kind,
        mapping={},
    )
    s["accounts"].append(a)
    return a


def get(items, id):
    return next(x for x in items if x["id"] == id)


def inspect(run, a, rows, start, end, closing, accept=False):
    check(0 <= len(rows) <= 10000 and type(closing) is int and abs(closing) < 10**12)
    check(
        str(date.fromisoformat(start)) == start
        and str(date.fromisoformat(end)) == end
        and start <= end
    )
    seen = set()
    prior = set()
    matches = set()
    for d, m, v, i in run(
        "select day,memo,cash,external_id from journal where source=? and batch not in (select original from reversals union all select correction from reversals)",
        a["id"],
    ):
        if i:
            prior.add(i)
        matches.add((d, m, v))
    warning = []
    invalid = []
    for n, (d, m, v, k, c, i) in enumerate(rows):
        check(
            start <= d <= end
            and str(date.fromisoformat(d)) == d
            and type(v) is int
            and 0 < abs(v) < 10**12
            and isinstance(m, str)
            and 0 < len(m) <= 160
            and isinstance(i, str)
            and len(i) <= 120
        )
        if (
            k not in family.categories(a["kind"])
            or c != a["currency"]
            or (i and (i in prior or i in seen))
        ):
            invalid.append(n)
        if (d, m, v) in matches:
            warning.append(n)
        matches.add((d, m, v))
        seen.add(i)
    backfill = end < a["start"]
    delta = sum(r[2] for r in rows)
    expected = a["opening"] if backfill else a["balance"] + delta
    if backfill:
        check(
            not a.get("opened")
            and date.fromisoformat(end) + timedelta(days=1)
            == date.fromisoformat(a["start"]),
            "Older statements must end just before coverage starts",
        )
        check(abs(expected - delta) < 10**12)
    else:
        check(
            start >= a["start"] and not a.get("closed"),
            "Check account dates or undo the closing statement",
        )
        nxt = (
            str(date.fromisoformat(a["through"]) + timedelta(days=1))
            if a["through"]
            else a["start"]
        )
        check(start <= nxt, "Missing coverage from " + nxt)
        check(end >= a["through"], "Statement already covered")
    if accept:
        check(not invalid, "Resolve currency, category or repeated ID")
        check(expected == closing, "Closing balance does not reconcile")
    return dict(expected=expected, warning=warning, invalid=invalid)


def confirm(
    run,
    s,
    a,
    rows,
    start,
    end,
    closing,
    duplicates=False,
    mapping=None,
    *,
    opened=False,
    closed=False,
    source="",
    created=False,
    terms=None,
    positions=None,
    installments=None,
    sales=None,
):
    check(end <= s["day"])
    backfill = end < a["start"]
    check(
        not opened or (backfill or (not a["through"] and start == a["start"])),
        "Opening must be the first covered day",
    )
    check(
        not closed or (not backfill and closing == 0),
        "A final statement must reconcile to zero",
    )
    if source:
        check(
            isinstance(source, str)
            and len(source) == 64
            and a.get("source", source) == source
            and not any(x != a and x.get("source") == source for x in s["accounts"]),
            "Statement belongs to another account",
        )
    report = inspect(run, a, rows, start, end, closing, True)
    check(not report["warning"] or duplicates, "Confirm possible duplicates")
    batch = uid()
    previous = dict(a)
    edge = closing - sum(row[2] for row in rows) if backfill else closing
    check(a["kind"] not in family.DEBT or edge <= 0, "Enter debt as a negative balance")
    check(
        a["kind"] != family.INVESTMENT or edge >= 0,
        "Investment value must be nonnegative",
    )
    terms = {} if terms is None else terms
    detail = instruments.details(a, end, closing, terms, positions, installments)
    realized = lots.disposals(
        s, a, detail.get("holdings"), [] if sales is None else sales, start, end
    )
    if not backfill:
        if "schedule" in detail:
            first = detail["schedule"][0]
            terms = dict(payment=first["payment"], due=first["day"])
        family.update_terms(a, terms, end)
        for key in ("holdings", "schedule", "contract"):
            a.pop(key, None)
        a.update(detail)
    if rows:
        run("select 1").executemany(
            (
                "insert into journal values("
                + ",".join(["%s" if os.getenv("DATABASE_URL") else "?"] * 10)
                + ")"
            ),
            [
                (batch, n, a["id"], d, m, k, c, v, -v, i)
                for n, (d, m, v, k, c, i) in enumerate(rows)
            ],
        )
    s["batches"].append(
        dict(
            id=batch,
            source=a["id"],
            start=start,
            end=end,
            count=len(rows),
            previous=previous,
            historical=detail if backfill else None,
            sales=realized,
            created=created,
            accountName=a["name"],
            undone=False,
        )
    )
    if source:
        a["source"] = source
    if opened:
        a["opened"] = True
    if closed:
        a["closed"] = end
    if backfill:
        a.update(start=start, opening=closing - sum(r[2] for r in rows))
    else:
        a.update(balance=closing, through=end, stale=False, mapping=mapping or {})


def undo(run, s, bid):
    correction = uid()
    b = get(s["batches"], bid)
    a = get(s["accounts"], b["source"])
    check(
        b
        == next(
            x
            for x in reversed(s["batches"])
            if x["source"] == a["id"] and not x["undone"]
        ),
        "Undo the newest statement first",
    )
    run(
        "insert into journal select ?,seq,source,day,memo,kind,currency,-cash,-contra,external_id from journal where batch=?",
        correction,
        bid,
    )
    run("insert into reversals values(?,?)", bid, correction)
    b["undone"] = True
    if b.get("created"):
        s["accounts"].remove(a)
    else:
        if "id" in b["previous"]:
            a.clear()
        a.update(b["previous"])


def legacy_csv():
    return b"""date,description,amount,category,currency,id
2026-06-01,Payroll deposit,10000,Income,USD,1
2026-06-02,Home rent,-3200,Spend,USD,2
2026-06-07,Index fund,-2000,Invest,USD,3
2026-06-10,Loan principal,-500,Principal,USD,4
2026-06-13,Groceries and household,-1200,Spend,USD,5
2026-06-18,Childcare,-1100,Spend,USD,6"""


def demo_csv():
    # The cash flow is unchanged, with a more granular synthetic shopping history.
    lines = legacy_csv().decode().splitlines()[:-2]
    purchases = [
        (1, "School lunches", 75),
        (3, "Market", 146),
        (4, "Train passes", 94),
        (5, "Pharmacy", 38),
        (6, "Swim lessons", 165),
        (8, "Market", 128),
        (9, "Fuel", 65),
        (11, "Books", 34),
        (12, "Family dinner", 117),
        (13, "Market", 142),
        (15, "Garden supplies", 56),
        (16, "Groceries", 104),
        (17, "Coffee", 36),
        (18, "Childcare", 1100),
    ]
    for n, (day, name, amount) in enumerate(purchases, 5):
        lines.append(f"2026-06-{day:02d},{name},-{amount},Spend,USD,{n}")
    return "\n".join(lines).encode()


def upgrade_demo(run):
    rev, s = read(run)
    if not s.get("demo") or "credit" in s:
        return
    s["credit"] = dict(limit=1500000, owed=360000, day=s["day"])
    if s["version"] == 1 and not s.get("proposal"):
        s["policy"]["budget"] = 800000
    if len(s["batches"]) == 1 and not s["batches"][0]["undone"]:
        b = s["batches"][0]
        old = run(
            "select day,memo,cash,kind,currency,external_id from journal where batch=? order by seq",
            b["id"],
        )
        if [list(row) for row in old] == parse(legacy_csv(), {}):
            stale = get(s["accounts"], b["source"])["stale"]
            undo(run, s, b["id"])
            a = get(s["accounts"], b["source"])
            confirm(run, s, a, parse(demo_csv(), {}), b["start"], b["end"], 1200000)
            a["stale"] = stale
    save(run, rev, s)


def initialize(demo, day, bootstrap=""):
    with transaction() as run:
        for q in (ROOT / "schema.sql").read_text().split(";"):
            if q.strip():
                run(q)
        if run("select id from household").fetchone():
            if demo:
                upgrade_demo(run)
            return
        s = empty("2026-06-18" if demo else day)
        s.update(demo=demo, bootstrap=bootstrap)
        if demo:
            a = account(s, "Everyday checking", "USD", 1000000, "2026-06-01")
            confirm(run, s, a, parse(demo_csv(), {}), a["start"], s["day"], 1200000)
            s.update(
                credit=dict(limit=1500000, owed=360000, day=s["day"]),
                policy=dict(
                    budget=800000,
                    asof=s["day"],
                    floor=1000000,
                    held=0,
                    target=30,
                    room=500000,
                    events=[
                        dict(day="2026-06-25", name="Upcoming bill", amount=-150000)
                    ],
                ),
                version=1,
            )
        run("insert into household values(1,0,?)", json.dumps(s))


def read(run):
    revision, body = run("select revision,body from household").fetchone()
    return revision, json.loads(body)


def save(run, rev, s):
    check(
        run(
            "update household set revision=revision+1,body=? where revision=?",
            json.dumps(s),
            rev,
        ).rowcount
        == 1,
        "Reload to see changes",
    )


def calendar(run, s, month):
    from calendar import monthrange

    first = date.fromisoformat(month + "-01")
    check(first.isoformat() == month + "-01" and month <= s["day"][:7])
    count = monthrange(first.year, first.month)[1]
    last = min(s["day"], f"{month}-{count}")
    accounts = [
        a
        for a in s["accounts"]
        if (not a.get("closed") or a["closed"] >= str(first))
        and (not a.get("opened") or a["start"] <= last)
    ]
    covered = bool(accounts) and all(
        not a["stale"]
        and not a["gap"]
        and (a.get("opened", False) or a["start"] <= str(first))
        and a["through"] >= min(last, a.get("closed", last))
        for a in accounts
    )
    fx = Decimal(s["fx"]) / 1000000
    missing = any(a["currency"] == "INR" for a in accounts) and s["fxDate"] != s["day"]
    days = [0] * count
    if not missing:
        totals = {}
        # Allocate FX rounding by cumulative totals, matching the monthly ledger.
        for day, k, c, v in run(
            "select day,kind,currency,sum(cash) from journal where day>=? and day<=? and kind in ('Spend','Interest') group by day,kind,currency order by day",
            str(first),
            last,
        ):
            if c == "INR":
                prev = totals.get(k, 0)
                totals[k] = prev + v
                v = rounded((prev + v) * fx) - rounded(prev * fx)
            days[int(day[-2:]) - 1] -= v
    return dict(
        month=month, days=None if missing else days, covered=covered and not missing
    )


def snapshot(s, decision, cash, cal):
    policy = s.get("policy") or {}
    limit = policy.get("budget")
    credit = s.get("credit")
    current = credit and credit["day"] == s["day"]
    available = (
        max(0, credit["limit"] - credit["owed"])
        if current and credit["limit"] is not None
        else None
    )
    spent = sum(cal["days"]) if cal["covered"] else None
    bills = sum(
        -e["amount"]
        for e in policy.get("events", [])
        if e["amount"] < 0 and e["day"][:7] == s["day"][:7] and e["day"] > s["day"]
    )
    remaining = limit - spent if limit is not None and spent is not None else None
    free = decision.get("free")
    flexible = remaining - bills if remaining is not None and free is not None else None
    return dict(
        asOf=s["day"],
        currency="USD",
        cash=cash,
        free=free,
        availableCredit=available,
        owed=credit["owed"] if current else None,
        budget=limit,
        spent=spent,
        remaining=remaining,
        bills=bills if free is not None else None,
        flexible=flexible,
        discretionary=max(0, min(flexible, free)) if flexible is not None else None,
        daysLeft=len(cal["days"] or []) - int(s["day"][-2:]),
    )


def dashboard(run, s):
    s, pricing = market.mark(s)
    fx = Decimal(s["fx"]) / 1000000

    def usd(value, c):
        return rounded(value * fx) if c == "INR" else value

    active = [a for a in s["accounts"] if not a.get("closed")]
    missing = any(a["currency"] == "INR" for a in active) and s["fxDate"] != s["day"]
    graph = family.balances(s, usd, missing)
    cash = (graph["totals"] or {}).get("cash", 0)
    liquid = any(a["kind"] in family.CASH for a in active)
    sources = {a["id"]: a["kind"] for a in s["accounts"]}
    recurring, estimates, adjustment = (
        family.predict(run, s, usd) if not missing else ([], [], 0)
    )
    graph.update(
        links=family.links(run, s),
        recurring=recurring,
        estimates=estimates,
        combined=instruments.combined_positions(active),
        pricing=pricing,
    )
    policy = s.get("policy")
    state = dict(s)
    if graph["cards"]:
        state["credit"] = graph["credit"]
    if policy:
        state["policy"] = dict(
            policy, events=policy["events"] + [e for e in estimates if e["amount"] < 0]
        )
    loans = []
    observed_contract_cost = 0
    months = []
    for begin, end in [(0, None), (2, None), (11, None), (12, 11), (1, 0)]:
        values = {}
        unavailable = False
        loan_delta = {}
        loan_interest = {}
        grouped = {}
        for source, k, c, v in run(
            "select source,kind,currency,sum(cash) from journal where day>=? and day<? group by source,kind,currency",
            period(s["day"], begin),
            period(s["day"], end) if end is not None else "9999-12-31",
        ):
            if c == "INR" and v and s["fxDate"] != s["day"]:
                unavailable = True
            kind = sources.get(source)
            if not v or not kind:
                continue
            if kind == family.INVESTMENT and k == "Transfer":
                values["Invest"] = values.get("Invest", 0) - usd(v, c)
            if kind in ("Mortgage", "Loan") and k in ("Transfer", "Interest"):
                loan_delta[source] = loan_delta.get(source, 0) + usd(v, c)
                if k == "Interest":
                    loan_interest[source] = max(0, -usd(v, c))
            # Aggregate by currency before conversion, as the calendar does.
            grouped[k, c] = grouped.get((k, c), 0) + v
        for (k, c), v in grouped.items():
            values[k] = values.get(k, 0) + usd(v, c)
        principal = sum(max(0, v) for v in loan_delta.values())
        values["Principal"] = values.get("Principal", 0) - principal
        if begin == 0:
            for a in s["accounts"]:
                monthly = loan_delta.get(a["id"], 0)
                if a.get("schedule"):
                    # Replace this month's actual loan allocation with future installments.
                    observed_contract_cost += max(0, monthly) + loan_interest.get(
                        a["id"], 0
                    )
                elif monthly > 0:
                    loans.append(
                        [
                            -usd(a["balance"], a["currency"]),
                            monthly,
                            loan_interest.get(a["id"], 0),
                        ]
                    )
        months.append(None if unavailable else allocation(values))
    cal = calendar(run, s, s["day"][:7])
    decision = (
        decide(state, months[0], cash)
        if months[0]
        else dict(block="Update the INR rate")
    )
    if not liquid:
        decision = dict(block="Add a cash account")
    if not cal["covered"] and "block" not in decision:
        decision = dict(block="Reconcile full month")
    available = None if missing or not liquid else cash
    graph["base"] = None
    graph["expected"] = None
    if "block" not in decision:
        _, _, invest, _, residual = months[0]["amounts"]
        totals = graph["totals"]
        graph["base"] = [
            cash,
            totals["investments"],
            residual + adjustment + observed_contract_cost,
            invest,
            totals["debt"],
            loans,
            instruments.forecast(s, usd),
            market.projection_inputs(active, usd),
        ]
        graph["expected"] = decision["points"][-1][1] + sum(
            e["amount"]
            for e in estimates
            if e["amount"] > 0 and e["day"] <= decision["until"]
        )
    return dict(
        family=graph,
        calendar=cal,
        overview=snapshot(state, decision, available, cal),
        cash=available,
        months=[] if missing else months,
        decision=decision,
    )
