import random
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP
from decimal import Decimal as D


def check(ok, msg="Check your inputs"):
    if not ok:
        raise ValueError(msg)


def number(text):
    check(
        isinstance(text, str) and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?", text),
        "Use nonnegative decimals with up to eight fractional digits",
    )
    return D(text)


def rounded(x):
    return int(D(x).quantize(D(1), rounding=ROUND_HALF_UP))


def period(day, n):
    d = date.fromisoformat(day).replace(day=1)
    for _ in range(n):
        d = (d - timedelta(days=1)).replace(day=1)
    return str(d)


def allocation(values):
    i = values.get("Income", 0)
    s = -values.get("Spend", 0) - values.get("Interest", 0)
    v = -values.get("Invest", 0)
    p = -values.get("Principal", 0)
    amounts = [i, s, v, p, i - s - v - p]
    return dict(
        amounts=amounts,
        shares=[rounded(D(x) * 1000 / i) / 10 for x in amounts[1:]] if i > 0 else [],
        other=values.get("Other", 0),
        transfers=values.get("Transfer", 0),
    )


def decide(state, month, cash):
    day = date.fromisoformat(state["day"])
    p = state["policy"]
    income, _, invest, *_ = month["amounts"]
    active = [a for a in state["accounts"] if not a.get("closed")]
    for a in active:
        if a["stale"] or a["through"] != str(day) or a["gap"]:
            return dict(block="Reconcile " + a["name"])
        if a["currency"] != "USD" and state["fxDate"] != str(day):
            return dict(block="Update the INR rate")
    if not active:
        return dict(block="Add a cash account")
    if not p or p["asof"] != str(day):
        return dict(block="Review bills and contribution room")
    if income <= 0:
        return dict(block="Check this month’s income")
    if month["transfers"]:
        return dict(block="Match outstanding transfers")
    balance = cash
    points = [[str(day), balance]]
    for event in sorted(p["events"], key=lambda e: (e["day"], e["amount"])):
        if event["day"] <= str(day):
            return dict(block="Review past obligations")
        if event["day"] <= str(day + timedelta(days=30)):
            balance += event["amount"]
            points.append([event["day"], balance])
    low = min(x[1] for x in points)
    free = low - p["floor"] - p["held"]
    gap = max(0, rounded(D(income) * p["target"] / 100) - invest)
    caps = {
        "Cash reserve": max(0, free),
        "Investment target": gap,
        "Contribution room": p["room"],
    }
    action = min(caps.values())
    return dict(
        action=action,
        points=points,
        free=free,
        low=low - action,
        gap=gap - action,
        constraint=min(caps, key=caps.get),
        until=str(day + timedelta(days=30)),
    )


def debt_schedule(base):
    """Return outstanding debt and cash released after each individual payoff."""
    debt, loans = base[4:6] or (0, [])
    flows = base[6] if len(base) > 6 else []
    for month in range(240):
        released = 0
        if month < len(flows):
            payment, reduction = flows[month]
            released -= payment
            debt -= reduction
        for balance, principal, interest in loans:
            left = max(0, balance - month * principal)
            paid = min(left, principal)
            debt -= paid
            released += principal - paid + (interest if not left else 0)
        yield debt, released


def growth(rate, plan):
    # Annual basis points, a whole-percent tax assumption and 12 months.
    return 1 + (D(rate) - plan["fees"]) / 10_000 * (100 - plan["tax"]) / 100 / 12


def holding_curve(base, plan):
    # Equal-rate positions compound together. Reuse the curve for simulations
    # and solver iterations rather than recalculating every holding per path.
    groups = {}
    for amount, rate in base[7] if len(base) > 7 else []:
        factor = growth(plan["rate"] if rate is None else rate, plan)
        groups[factor] = groups.get(factor, 0) + amount
    if not groups:
        return []
    totals = [sum(groups.values())]
    for _ in range(240):
        for factor in groups:
            groups[factor] *= factor
        totals.append(sum(groups.values()))
    return totals


def project(base, plan, shock=None, curve=None, breakdown=False):
    cash, assets, monthly, contribution = base[:4]
    factor = growth(plan["rate"], plan)
    if curve is None:
        curve = holding_curve(base, plan)
    scale = D(1)
    if curve:
        assets -= curve[0]
    positions = []
    inflation = 1 + D(plan["inflation"]) / 120000
    out = []
    breach = None
    hit = None
    for m, (debt, released) in enumerate(debt_schedule(base), 1):
        change = sum(
            e["amount"] for e in plan["changes"] if e["start"] <= m <= e["end"]
        )
        cash += released
        cash += monthly + change - plan["extra"]
        noise = shock[m - 1] if shock else 0
        assets = rounded(assets * (factor + noise)) + contribution + plan["extra"]
        invested = 0
        if curve:
            # Cash additions earn the plan rate. Net withdrawals draw down
            # unallocated assets first, then reduce existing positions pro rata.
            scale *= max(0, 1 + noise)
            invested = rounded(curve[m] * scale)
            if assets < 0 and invested:
                sold = min(-assets, invested)
                scale *= D(invested - sold) / invested
                invested -= sold
                assets += sold
        total = assets + invested
        if cash < plan["floor"] and breach is None:
            breach = m
        if total >= plan["goal"] and hit is None:
            hit = m
        if m in [12, 60, 120, 240]:
            out.append(
                [cash + total - debt, rounded((cash + total - debt) / inflation**m)]
            )
            if breakdown and curve:
                # Allocate rounding cumulatively so displayed positions tie out.
                cumulative = D(0)
                values = []
                for amount, rate in base[7]:
                    prev = rounded(cumulative)
                    cumulative += (
                        amount
                        * growth(plan["rate"] if rate is None else rate, plan) ** m
                        * scale
                    )
                    values.append(rounded(cumulative) - prev)
                positions.append(values)
    result = dict(years=out, breach=breach, hit=hit)
    if positions:
        result["positions"] = positions
    return result


def simulate(base, plan):
    rng = random.Random(42)
    outcomes = []
    curve = holding_curve(base, plan)
    for _ in range(200):
        shocks = [
            D(str(rng.gauss(0, plan["vol"] / 10000 / 12**0.5))) for _ in range(240)
        ]
        outcomes.append(project(base, plan, shocks, curve))
    ends = sorted(x["years"][-1][0] for x in outcomes)
    return dict(
        bands=[ends[i] for i in [19, 99, 179]],
        success=sum(bool(x["hit"] and not x["breach"]) for x in outcomes) / 2,
    )


def solve(base, plan):
    """Largest immediate purchase and smallest feasible level monthly top-up by month 240."""
    cash, assets, monthly, contribution = base[:4]
    available = cash - plan["floor"]
    cap = None
    for m, (debt, released) in enumerate(debt_schedule(base), 1):
        cash += released
        cash += monthly + sum(
            e["amount"] for e in plan["changes"] if e["start"] <= m <= e["end"]
        )
        available = min(available, cash - plan["floor"] - m * plan["extra"])
        limit = (cash - plan["floor"]) // m
        cap = limit if cap is None else min(cap, limit)

    curve = holding_curve(base, plan)

    def reaches(extra):
        return project(base, {**plan, "extra": extra}, curve=curve)["hit"] is not None

    required = None
    if base[0] >= plan["floor"] and cap >= 0 and reaches(cap):
        low = 0
        while low < cap:
            mid = (low + cap) // 2
            if reaches(mid):
                cap = mid
            else:
                low = mid + 1
        required = low
    return dict(purchase=max(0, available), required=required)
