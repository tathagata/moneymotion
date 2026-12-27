"""Derive family balances and dated estimates from the current, unreversed ledger."""

import re
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from engine import check, rounded

CASH = ("Checking", "Savings", "Cash")
DEBT = ("Credit Card", "Mortgage", "Loan")
INVESTMENT = "Investment"
TYPES = (*CASH, *DEBT, INVESTMENT)


def categories(kind):
    if kind == INVESTMENT:
        return ("Transfer", "Market", "Other")
    if kind in DEBT:
        return (
            ("Transfer", "Interest", "Other", "Spend")
            if kind == "Credit Card"
            else ("Transfer", "Interest", "Other")
        )
    return ("Income", "Spend", "Invest", "Principal", "Interest", "Transfer", "Other")


def update_terms(a, terms, end):
    check(isinstance(terms, dict) and set(terms) <= {"limit", "payment", "due"})
    check(not terms or a["kind"] in DEBT)
    if "limit" in terms:
        check(
            a["kind"] == "Credit Card"
            and type(terms["limit"]) is int
            and 0 <= terms["limit"] < 10**12
        )
        a["limit"] = terms["limit"]
    if "payment" in terms or "due" in terms:
        check(
            type(terms.get("payment")) is int
            and 0 < terms["payment"] < 10**12
            and str(date.fromisoformat(terms["due"])) == terms["due"] > end,
            "Enter a positive payment and a due date after the statement",
        )
        a.update(payment=terms["payment"], due=terms["due"])
    else:
        a.pop("payment", None)
        a.pop("due", None)


def balances(s, usd, missing):
    active = [a for a in s["accounts"] if not a.get("closed")]
    owners = {}
    cards = [a for a in active if a["kind"] == "Credit Card"]
    for a in active:
        bucket = owners.setdefault(a["owner"], dict(cash=0, investments=0, debt=0))
        v = usd(a["balance"], a["currency"])
        if a["kind"] in CASH:
            bucket["cash"] += v
        elif a["kind"] in DEBT:
            bucket["debt"] -= v
        else:
            bucket["investments"] += v
    totals = {
        k: sum(x[k] for x in owners.values()) for k in ("cash", "investments", "debt")
    }
    totals["net"] = totals["cash"] + totals["investments"] - totals["debt"]
    credit = None
    if (
        cards
        and not missing
        and all(not a["stale"] and a["through"] == s["day"] for a in cards)
    ):
        owed = sum(usd(max(0, -a["balance"]), a["currency"]) for a in cards)
        limit = (
            sum(usd(a["limit"], a["currency"]) for a in cards)
            if all("limit" in a for a in cards)
            else None
        )
        credit = dict(day=s["day"], owed=owed, limit=limit)
    return dict(
        totals=None if missing else totals,
        owners={} if missing else owners,
        credit=credit,
        cards=any(a["kind"] == "Credit Card" for a in s["accounts"]),
        current=bool(active)
        and not missing
        and all(
            not a["stale"] and not a["gap"] and a["through"] == s["day"] for a in active
        ),
    )


def normalize(memo):
    return " ".join(re.findall(r"[^\W_]+", memo.casefold()))


def advance(d, cadence, anchor):
    if cadence != "monthly":
        return d + timedelta(days=7 if cadence == "weekly" else 14)
    y, m = d.year + d.month // 12, d.month % 12 + 1
    return date(y, m, min(anchor, monthrange(y, m)[1]))


def predict(run, s, usd):
    today = date.fromisoformat(s["day"])
    active = {a["id"]: a for a in s["accounts"] if not a.get("closed")}
    groups = defaultdict(list)
    # Even the shortest supported pattern needs twelve days of coverage.
    eligible = {
        i for i, a in active.items() if a["start"] <= str(today - timedelta(days=12))
    }
    rows_to_scan = (
        run(
            """
        select source, day, memo, kind, cash from journal
        where day>=? and day<=? and kind in ('Income','Spend','Interest','Transfer')
        and batch not in (select original from reversals union all select correction from reversals)
        order by day,seq""",
            str(today - timedelta(days=120)),
            str(today),
        )
        if eligible
        else ()
    )
    for source, day, memo, kind, v in rows_to_scan:
        if source not in eligible:
            continue
        if kind == "Transfer":
            # Infer the cash outflow on the recipient side only. An explicit
            # statement payment overrides inferred payments for that account.
            a = active[source]
            if (
                a["kind"] in CASH
                or v <= 0
                or a.get("due")
                or (a["kind"] in DEBT and not a["balance"])
            ):
                continue
            v = -v
        elif (kind == "Income") != (v > 0):
            continue
        key = normalize(memo)
        if key:
            groups[source, key, kind].append((date.fromisoformat(day), v, memo))
    recurring = []
    scheduled = []
    adjustment = 0
    for (source, key, kind), rows in groups.items():
        if len(rows) < 3:
            continue
        last = rows[-3:]
        intervals = [(b[0] - a[0]).days for a, b in zip(last, last[1:])]
        cadence = next(
            (
                name
                for name, lo, hi in (
                    ("weekly", 6, 8),
                    ("biweekly", 12, 16),
                    ("monthly", 26, 35),
                )
                if all(lo <= gap <= hi for gap in intervals)
            ),
            None,
        )
        typical = median(r[1] for r in last)
        if not cadence or any(
            abs(v - typical) > abs(typical) * 0.2 for _, v, _ in last
        ):
            continue
        anchor = max(r[0].day for r in last)
        d = advance(last[-1][0], cadence, anchor)
        if d <= today:
            continue
        a = active[source]
        amount = usd(typical, a["currency"])
        cash = a["kind"] in CASH or kind == "Transfer"
        recurring.append(
            dict(
                source=source,
                name=last[-1][2],
                cadence=cadence,
                amount=amount,
                next=str(d),
                cash=cash,
            )
        )
        if kind != "Transfer" and (cash or a["kind"] == "Credit Card"):
            observed = sum(
                v
                for day, v, _ in rows
                if day.month == today.month and day.year == today.year
            )
            annual = {"weekly": 52, "biweekly": 26, "monthly": 12}[cadence]
            adjustment += rounded(Decimal(amount) * annual / 12) - usd(
                observed, a["currency"]
            )
        if cash:
            while d <= today + timedelta(days=30):
                scheduled.append(
                    dict(name=last[-1][2], day=str(d), amount=amount, source=source)
                )
                d = advance(d, cadence, anchor)
    for a in active.values():
        if a.get("schedule"):
            for i, row in enumerate(a["schedule"]):
                if i and date.fromisoformat(row["day"]) > today + timedelta(days=30):
                    break
                scheduled.append(
                    dict(
                        name=a["name"],
                        day=row["day"],
                        amount=-usd(row["payment"], a["currency"]),
                        source=a["id"],
                    )
                )
        elif a.get("due") and a["balance"] < 0:
            scheduled.append(
                dict(
                    name=a["name"],
                    day=a["due"],
                    amount=-usd(a["payment"], a["currency"]),
                    source=a["id"],
                )
            )
    # One confirmed event can replace at most one estimate.
    confirmed = list((s.get("policy") or {}).get("events", []))
    estimates = []
    for e in scheduled:
        match = next(
            (
                x
                for x in confirmed
                if x["amount"] * e["amount"] > 0
                and abs(
                    (date.fromisoformat(x["day"]) - date.fromisoformat(e["day"])).days
                )
                <= 3
                and (
                    normalize(x.get("name", "")) == normalize(e["name"])
                    or (x["amount"] == e["amount"] and x["day"] == e["day"])
                )
            ),
            None,
        )
        if match:
            confirmed.remove(match)
        else:
            estimates.append(e)
    return (
        sorted(recurring, key=lambda x: x["next"]),
        sorted(estimates, key=lambda x: x["day"]),
        adjustment,
    )


def links(run, s):
    """Only connect unambiguous opposite entries. Preserve the original currency."""
    pairs = defaultdict(lambda: [[], []])
    for day, currency, v, source in run(
        """select day,currency,cash,source from journal
        where kind='Transfer' and day>=? and batch not in
        (select original from reversals union all select correction from reversals)
        order by day desc""",
        str(date.fromisoformat(s["day"]) - timedelta(days=365)),
    ):
        pairs[day, currency, abs(v)][int(v > 0)].append(source)
    return [
        dict(day=day, currency=c, amount=v, sender=out[0], receiver=inc[0])
        for (day, c, v), (out, inc) in pairs.items()
        if len(out) == len(inc) == 1 and out != inc
    ][:50]
