"""Specific-lot tracking in native account currency. Never infer proceeds."""

import re
from datetime import date
from decimal import Decimal

from engine import check, number, rounded


def identifier(value):
    check(
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._:/-]{1,80}", value),
        "Supply a stable lot or sale ID",
    )
    return value


def normalize(items, end):
    """Combine distinct open lots into one holding, retaining their basis."""

    groups = {}
    ordered = []
    for item in items:
        if "lot" not in item:
            check("lots" not in item, "Use individual Lot rows")
            ordered.append(item)
            continue
        symbol = item["symbol"].strip().upper()
        key = identifier(item["lot"])
        acquired = item["acquired"]
        check(
            str(date.fromisoformat(acquired)) == acquired <= end,
            "Check the lot acquisition date",
        )
        quantity = number(item["quantity"])
        basis = item["basis"]
        check(
            quantity > 0 and type(basis) is int and 0 <= basis < 10**12,
            "Supply a positive lot quantity and total cost basis",
        )
        if symbol not in groups:
            ordered.append(symbol)
        group = groups.setdefault(
            symbol,
            dict(
                symbol=symbol,
                quantity=Decimal(0),
                basis=0,
                price=item["price"],
                rate=item.get("rate"),
                lots={},
            ),
        )
        check(
            key not in group["lots"]
            and number(item["price"]) == number(group["price"])
            and group["rate"] == item.get("rate"),
            "Use distinct lots with one price and return per holding",
        )
        group["lots"][key] = dict(
            id=key, acquired=acquired, quantity=item["quantity"], basis=basis
        )
        group["quantity"] += quantity
        group["basis"] += basis
    for entry in ordered:
        if isinstance(entry, dict):
            yield entry
            continue
        group = groups[entry]
        yield dict(
            group,
            quantity=format(group["quantity"], "f"),
            lots=list(group["lots"].values()),
        )


def disposals(s, a, positions, sales, start, end):
    check(isinstance(sales, list) and len(sales) <= 10000)
    if not sales:
        return []
    check(
        a["kind"] == "Investment" and positions is not None and end >= a["start"],
        "Include the closing positions with a sale",
    )
    previous = {
        (p["symbol"], lot["id"]): dict(lot)
        for p in a.get("holdings", [])
        for lot in p.get("lots", [])
    }
    remaining = {
        (p["symbol"], lot["id"]): lot for p in positions for lot in p.get("lots", [])
    }
    seen = {
        r["id"]
        for b in s["batches"]
        if b["source"] == a["id"] and not b["undone"]
        for r in b.get("sales", [])
    }
    result = []
    touched = set()
    for sale in sorted(sales, key=lambda x: x["day"]):
        sid = identifier(sale["id"])
        check(sid not in seen, "Repeated sale ID")
        seen.add(sid)
        symbol = sale["symbol"].strip().upper()
        key = (symbol, identifier(sale["lot"]))
        check(key in previous, "Sale must reference a previously imported open lot")
        lot = previous[key]
        day = sale["day"]
        check(
            str(date.fromisoformat(day)) == day
            and start <= day <= end
            and day >= lot["acquired"],
            "Check the sale date",
        )
        qty = number(sale["quantity"])
        held = Decimal(lot["quantity"])
        proceeds = sale["proceeds"]
        check(
            0 < qty <= held and type(proceeds) is int and 0 <= proceeds < 10**12,
            "Check quantity sold and net proceeds",
        )
        basis = rounded(Decimal(lot["basis"]) * qty / held)
        result.append(
            dict(
                id=sid,
                symbol=symbol,
                lot=lot["id"],
                acquired=lot["acquired"],
                day=day,
                quantity=sale["quantity"],
                basis=basis,
                proceeds=proceeds,
                gain=proceeds - basis,
            )
        )
        lot.update(quantity=format(held - qty, "f"), basis=lot["basis"] - basis)
        touched.add(key)
    for key in touched:
        lot = previous[key]
        actual = remaining.get(key)
        check(
            (not Decimal(lot["quantity"]) and not actual)
            or (
                actual
                and Decimal(actual["quantity"]) == Decimal(lot["quantity"])
                and actual["basis"] == lot["basis"]
                and actual["acquired"] == lot["acquired"]
            ),
            "Closing lot quantity or cost does not reconcile to the sale",
        )
    return result
