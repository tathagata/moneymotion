"""Opt-in server-side pricing. The cache is process-local, never journaled."""

import http.client
import json
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal
from threading import Lock
from urllib.parse import urlencode

from engine import check, number, rounded

CACHE_SECONDS = 300
MAX_AGE = 4 * 86400
_cache = {}
_attempt = {}
_lock = Lock()


def configured():
    return bool(os.getenv("TWELVE_DATA_API_KEY"))


def settings(s, account, symbol, quote, rate):
    check(
        not account.get("closed")
        and any(x["symbol"] == symbol for x in account.get("holdings", []))
    )
    check(
        isinstance(quote, str)
        and (
            not quote
            or (
                symbol != "CASH"
                and re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,24}(:[A-Z0-9.-]{1,16})?", quote)
            )
        ),
        "Enter a ticker or ticker:exchange",
    )
    check(
        rate is None or type(rate) is int and -10000 <= rate <= 10000,
        "Use a return between -100% and 100%",
    )
    s.setdefault("preferences", {}).setdefault(account["id"], {})[symbol] = dict(
        quote=quote, rate=rate
    )


def preference(s, a, p):
    return s.get("preferences", {}).get(a["id"], {}).get(p["symbol"], {})


def targets(s):
    return sorted(
        {
            preference(s, a, p)["quote"]
            for a in s["accounts"]
            if not a.get("closed")
            for p in a.get("holdings", [])
            if preference(s, a, p).get("quote")
        }
    )


def request(symbols):
    conn = http.client.HTTPSConnection("api.twelvedata.com", timeout=5)
    try:
        conn.request(
            "GET",
            "/quote?" + urlencode({"symbol": ",".join(symbols)}),
            headers={"Authorization": "apikey " + os.environ["TWELVE_DATA_API_KEY"]},
        )
        response = conn.getresponse()
        if response.status != 200:
            return {}
        data = json.loads(response.read(256001))
        if not isinstance(data, dict):
            return {}
        return {symbols[0]: data} if len(symbols) == 1 and "symbol" in data else data
    finally:
        conn.close()


def validate(symbol, data, now):
    ticker, _, exchange = symbol.partition(":")
    if (
        not isinstance(data, dict)
        or data.get("symbol") != ticker
        or data.get("status") == "error"
    ):
        return None
    if exchange and exchange not in (data.get("exchange"), data.get("mic_code")):
        return None
    stamp = (
        data.get("last_quote_at") or data.get("last_update_at") or data.get("timestamp")
    )
    if (
        type(stamp) is not int
        or not now - MAX_AGE <= stamp <= now + 60
        or data.get("currency") not in ("USD", "INR")
    ):
        return None
    try:
        price = number(data.get("close"))
    except ValueError:
        return None
    if price <= 0:
        return None
    return dict(
        price=str(data["close"]), currency=data["currency"], stamp=stamp, fetched=now
    )


def refresh(symbols):
    """Call outside the database transaction. Concurrent clients share a cooldown."""
    if not configured():
        return
    now = int(time.time())
    with _lock:
        for store in (_cache, _attempt):
            for key in list(store):
                if key not in symbols:
                    del store[key]
        due = sorted(
            (k for k in symbols if now - _attempt.get(k, 0) >= CACHE_SECONDS),
            key=lambda k: _attempt.get(k, 0),
        )[:50]
        _attempt.update(dict.fromkeys(due, now))
    if not due:
        return
    try:
        data = request(due)
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return
    with _lock:
        for key in due:
            quote = validate(key, data.get(key), now)
            if quote and quote["stamp"] >= _cache.get(key, {}).get("stamp", 0):
                _cache[key] = quote


def mark(s):
    """Copy only the valuation layer so the signed statement remains authoritative."""
    now = int(time.time())
    with _lock:
        prices = dict(_cache)
        attempts = dict(_attempt)
    accounts = []
    portfolio = {}
    for a in s["accounts"]:
        if a.get("closed") or not a.get("holdings"):
            accounts.append(a)
            continue
        items = []
        for p in a["holdings"]:
            pref = preference(s, a, p)
            symbol = pref.get("quote", "")
            rate = pref.get("rate")
            if rate is None:
                rate = p.get("rate")
            if rate is None and p["symbol"] == "CASH":
                rate = 0
            item = dict(
                p,
                quote=symbol,
                rate=rate,
                override=pref.get("rate"),
                statementPrice=p["price"],
                status="Statement",
            )
            q = prices.get(symbol)
            if symbol:
                item["status"] = "Quote unavailable"
                if not configured():
                    item["status"] = "Provider key missing"
                elif symbol not in attempts:
                    item["status"] = "Awaiting quote"
                elif q and q["currency"] != a["currency"]:
                    item["status"] = "Currency mismatch"
                elif q:
                    value = rounded(Decimal(p["quantity"]) * Decimal(q["price"]) * 100)
                    day = (
                        datetime.fromtimestamp(q["stamp"], timezone.utc)
                        .date()
                        .isoformat()
                    )
                    if (
                        now - q["fetched"] > 900
                        or now - q["stamp"] > MAX_AGE
                        or day < a["through"]
                        or value >= 10**12
                    ):
                        item["status"] = "Stale or invalid quote"
                    else:
                        item.update(
                            price=q["price"],
                            value=value,
                            asof=q["stamp"],
                            status="Cached quote"
                            if q["fetched"] < attempts[symbol]
                            else "Twelve Data",
                        )
            if p.get("lots"):
                # Round successive totals so per-lot valuations add up to the position.
                subtotal = Decimal(0)
                item["lots"] = []
                for lot in p["lots"]:
                    prior = rounded(subtotal)
                    subtotal += Decimal(lot["quantity"]) * Decimal(item["price"]) * 100
                    item["lots"].append(dict(lot, value=rounded(subtotal) - prior))
            items.append(item)
        marked = dict(a, holdings=items, balance=sum(x["value"] for x in items))
        accounts.append(marked)
        portfolio[a["id"]] = dict(value=marked["balance"], holdings=items)
    return dict(s, accounts=accounts), dict(
        configured=configured(), enabled=bool(targets(s)), portfolio=portfolio
    )


def projection_inputs(accounts, usd):
    """Allocate grouped FX rounding consistently, including unpriced cash positions."""
    result = []
    for a in accounts:
        cumulative = 0
        for p in a.get("holdings", []):
            before = usd(cumulative, a["currency"])
            cumulative += p["value"]
            result.append([usd(cumulative, a["currency"]) - before, p.get("rate")])
    return result
