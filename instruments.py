"""Statement snapshots and future obligations. All money totals are in minor units."""

import re
from calendar import monthrange
from datetime import date
from decimal import Decimal

from engine import check, number, rounded
from lots import normalize


def holdings(items, closing, end="9999-12-31"):
    check(isinstance(items, list) and 1 <= len(items) <= 1000)
    result = []
    seen = set()
    for item in normalize(items, end):
        symbol = item["symbol"].strip().upper()
        check(
            re.fullmatch(r"[A-Z0-9][A-Z0-9. /:_-]{0,39}", symbol)
            and symbol not in seen,
            "Use a unique symbol for each position",
        )
        seen.add(symbol)
        quantity = number(item["quantity"])
        price = number(item["price"])
        check(quantity > 0, "Holding quantities must be positive")
        basis = item.get("basis")
        check(basis is None or type(basis) is int and 0 <= basis < 10**12)
        rate = item.get("rate")
        check(
            rate is None or type(rate) is int and -10000 <= rate <= 10000,
            "Check the annual return assumption",
        )
        value = rounded(quantity * price * 100)
        result.append(
            dict(
                symbol=symbol,
                quantity=item["quantity"],
                price=item["price"],
                basis=basis,
                value=value,
                rate=rate,
                lots=item.get("lots", []),
            )
        )
    total = sum(p["value"] for p in result)
    check(
        total < 10**12 and (closing is None or total == closing),
        "Holdings must total the closing balance. Include brokerage cash at price 1.",
    )
    return result


def shifted(day, offset, anchor):
    year, index = divmod(day.year * 12 + day.month - 1 + offset, 12)
    return date(year, index + 1, min(anchor, monthrange(year, index + 1)[1]))


def lender_table(items, balance, end):
    check(isinstance(items, list) and 1 <= len(items) <= 600)
    schedule = []
    previous = end
    for row in items:
        due = row["day"]
        principal, interest = row["principal"], row["interest"]
        check(
            str(date.fromisoformat(due)) == due > previous,
            "Installments must follow the statement in increasing date order",
        )
        check(
            type(principal) is int
            and type(interest) is int
            and 0 <= principal <= balance
            and 0 <= interest < 10**12
            and balance > 0
            and 0 < principal + interest < 10**12,
            "Check installment principal and interest",
        )
        balance -= principal
        schedule.append(
            dict(
                day=due,
                principal=principal,
                interest=interest,
                payment=principal + interest,
                balance=balance,
            )
        )
        previous = due
    check(balance == 0, "Remaining installment principal must equal the debt balance")
    return schedule


def fixed_table(terms, balance, end):
    due = date.fromisoformat(terms["due"])
    count = terms["months"]
    rate = number(terms["apr"]) / 1200
    check(
        str(due) == terms["due"] > end
        and type(count) is int
        and 1 <= count <= 600
        and rate <= Decimal(1) / 12,
        "Check the next due date, annual rate and remaining monthly payments",
    )
    anchor = terms.get("anchor", due.day)
    payment = terms.get("payment")
    if payment is None:
        payment = rounded(
            balance * rate / (1 - (1 + rate) ** (-count))
            if rate
            else Decimal(balance) / count
        )
    check(
        type(payment) is int and 0 < payment < 10**12,
        "Check the principal and interest payment",
    )
    contract = dict(apr=terms["apr"], anchor=anchor, payment=payment)
    initial = balance
    items = []
    for i in range(count):
        interest = rounded(balance * rate)
        principal = balance if i == count - 1 else min(balance, payment - interest)
        check(principal > 0, "Monthly payment must cover interest and reduce principal")
        items.append(
            dict(
                day=str(shifted(due, i, anchor)), principal=principal, interest=interest
            )
        )
        balance -= principal
        if not balance:
            break
    return contract, lender_table(items, initial, end)


def details(a, end, closing, terms, positions=None, installments=None):
    """Validate submitted details or roll the prior contract to the new as-of date."""
    check(isinstance(terms, dict))
    backfill = end < a["start"]
    if positions is not None:
        check(a["kind"] == "Investment" and installments is None and not terms)
        if positions == [] and closing == 0:
            return dict(holdings=[])
        result = holdings(positions, closing, end)
        if not backfill:
            prior = {p["symbol"]: p for p in a.get("holdings", [])}
            for p in result:
                old = prior.get(p["symbol"], {})
                if (
                    old.get("lots")
                    and not p["lots"]
                    and Decimal(old["quantity"]) == Decimal(p["quantity"])
                    and p["basis"] in (None, old["basis"])
                ):
                    p.update(lots=old["lots"], basis=old["basis"])
        return dict(holdings=result)
    if (
        a["kind"] == "Investment"
        and not backfill
        and end == a["through"]
        and closing == a["balance"]
        and a.get("holdings")
    ):
        return dict(holdings=a["holdings"])
    fixed = "apr" in terms or "months" in terms
    if installments is not None or fixed:
        check(
            a["kind"] in ("Loan", "Mortgage") and closing < 0,
            "Schedules require an outstanding loan or mortgage",
        )
        if installments is not None:
            check(not terms, "Use either installment rows or fixed terms")
            return dict(schedule=lender_table(installments, -closing, end))
        check(
            set(terms)
            in ({"due", "apr", "months"}, {"due", "apr", "months", "payment"}),
            "Enter the rate, remaining months and next payment date",
        )
        contract, schedule = fixed_table(terms, -closing, end)
        return dict(contract=contract, schedule=schedule)
    if not backfill and closing < 0 and a.get("schedule"):
        future = [x for x in a["schedule"] if x["day"] > end]
        check(future, "Import revised terms for the outstanding balance")
        if a.get("contract"):
            updated = {
                **a["contract"],
                "months": len(future),
                "due": future[0]["day"],
                **terms,
            }
            check(set(terms) <= {"payment", "due"})
            if updated["due"] != future[0]["day"]:
                updated.pop("anchor")
            contract, schedule = fixed_table(updated, -closing, end)
            return dict(contract=contract, schedule=schedule)
        check(
            not terms
            or terms == dict(due=future[0]["day"], payment=future[0]["payment"]),
            "Replace the lender table to change payment terms",
        )
        return dict(schedule=lender_table(future, -closing, end))
    return {}


def forecast(s, usd):
    """Bucket contractual cash and principal by monthly anniversaries of today."""
    today = date.fromisoformat(s["day"])
    flows = []
    for a in s["accounts"]:
        if a.get("closed") or not a.get("schedule"):
            continue
        currency = a["currency"]
        prior = usd(-a["balance"], currency)
        for row in a["schedule"]:
            due = date.fromisoformat(row["day"])
            month = (due.year - today.year) * 12 + due.month - today.month
            if due <= shifted(today, month, today.day):
                month -= 1
            if month >= 240:
                break
            if month < 0:
                continue
            while len(flows) <= month:
                flows.append([0, 0])
            # Difference of converted balances avoids residual FX rounding debt.
            remaining = usd(row["balance"], currency)
            flows[month][0] += usd(row["payment"], currency)
            flows[month][1] += prior - remaining
            prior = remaining
    return flows


def combined_positions(accounts):
    """Combine matching statement identifiers without blending currencies or quotes."""
    groups = {}
    for a in accounts:
        if a.get("closed"):
            continue
        for item in a.get("holdings", []):
            key = (item["symbol"], a["currency"])
            group = groups.setdefault(
                key,
                dict(
                    symbol=key[0],
                    currency=key[1],
                    sources=[],
                    quantity=Decimal(0),
                    value=0,
                    basis=0,
                ),
            )
            group["sources"].append(a["id"])
            group["quantity"] += Decimal(item["quantity"])
            group["value"] += item["value"]
            group["basis"] = (
                None
                if group["basis"] is None or item["basis"] is None
                else group["basis"] + item["basis"]
            )
    return [
        dict(group, quantity=format(group["quantity"], "f"))
        for group in groups.values()
        if len(group["sources"]) > 1
    ]
