import csv
import io
import json
import re
import sys
from datetime import date
from decimal import Decimal

from defusedxml.ElementTree import fromstring


def money(s):
    if not re.fullmatch(r"-?\d{1,10}(?:\.\d{1,2})?", s):
        raise ValueError()
    return int(Decimal(s) * 100)


def parse(raw, mapping):
    return statement(raw, mapping)["rows"]


def statement(raw, mapping):
    info = {}

    text = raw.decode("utf-8-sig").strip()
    if text.startswith("<"):
        root = fromstring(text)
        cur = root.findtext(".//CURDEF")
        rows = []
        for t in root.findall(".//STMTTRN"):
            d = t.findtext("DTPOSTED")
            rows.append(
                [
                    date.fromisoformat(d[:8]).isoformat(),
                    t.findtext("NAME") or t.findtext("MEMO"),
                    money(t.findtext("TRNAMT")),
                    "Review",
                    cur,
                    t.findtext("FITID"),
                ]
            )
        if not rows or len(root.findall(".//CURDEF")) != 1:
            raise ValueError()
        cards = root.findall(".//CCACCTFROM")
        if root.findall(".//INVACCTFROM"):
            raise ValueError()
        bank = root.findall(".//BANKACCTFROM")
        if len(bank) + len(cards) > 1:
            raise ValueError()
        if cards:
            info.update(
                kind="Credit Card",
                institution=root.findtext(".//FI/FID") or root.findtext(".//FI/ORG"),
                account_id=cards[0].findtext("ACCTID"),
            )
        if bank:
            info.update(
                institution=bank[0].findtext("BANKID"),
                account_id=bank[0].findtext("ACCTID"),
                kind={"CHECKING": "Checking", "SAVINGS": "Savings"}.get(
                    bank[0].findtext("ACCTTYPE")
                ),
            )
        for field, tag in [("start", "DTSTART"), ("end", "DTEND")]:
            value = root.findtext(".//BANKTRANLIST/" + tag)
            if value:
                info[field] = date.fromisoformat(value[:8]).isoformat()
        balance = root.findtext(".//LEDGERBAL/BALAMT")
        if balance:
            info["closing"] = balance
        return describe(rows, info)
    reader = csv.DictReader(io.StringIO(text), strict=True)
    fields = ["date", "description", "amount", "category", "currency", "id"]
    if len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError()

    def row(r):
        d, m, a, k, c, i = [r.get(mapping.get(key, key), "").strip() for key in fields]
        if None in r or date.fromisoformat(d).isoformat() != d:
            raise ValueError()
        return [d, m, money(a), k or "Review", c, i]

    rows = []
    positions = []
    sales = []
    schedule = []
    currencies = set()
    balance_only = False
    for n, r in enumerate(reader):
        if n >= 10000 or None in r:
            raise ValueError()
        currencies.add(r.get(mapping.get("currency", "currency"), "").strip())
        details = {
            k: (r.get(k) or "").strip()
            for k in (
                "institution",
                "account_id",
                "account_name",
                "owner",
                "kind",
                "start",
                "end",
                "opening",
                "closing",
                "status",
                "limit",
                "payment",
                "due",
                "apr",
                "remaining_months",
            )
        }
        if n and details != info:
            raise ValueError()
        info = details
        category = r.get(mapping.get("category", "category"), "").strip()
        amount = r.get(mapping.get("amount", "amount"), "").strip()
        if category in ("Holding", "Lot"):
            basis = r.get("cost_basis", "").strip()
            if amount:
                raise ValueError()
            positions.append(
                dict(
                    symbol=r["symbol"].strip(),
                    quantity=r["quantity"].strip(),
                    price=r["price"].strip(),
                    basis=money(basis) if basis else None,
                )
            )
            if r.get("annual_return", "").strip():
                positions[-1]["rate"] = money(r["annual_return"].strip())
            if category == "Lot":
                positions[-1].update(
                    lot=r["lot_id"].strip(), acquired=r["acquired"].strip()
                )
        elif category == "Sale":
            if amount:
                raise ValueError()
            sales.append(
                dict(
                    symbol=r["symbol"].strip(),
                    quantity=r["quantity"].strip(),
                    lot=r["lot_id"].strip(),
                    id=r[mapping.get("id", "id")].strip(),
                    day=r[mapping.get("date", "date")].strip(),
                    proceeds=money(r["proceeds"].strip()),
                )
            )
        elif category == "Installment":
            principal = money(r["principal"].strip())
            interest = money(r["interest"].strip())
            if amount and money(amount) != principal + interest:
                raise ValueError()
            schedule.append(
                dict(
                    day=r[mapping.get("date", "date")].strip(),
                    principal=principal,
                    interest=interest,
                )
            )
        elif category == "Balance":
            balance_only = True
            if amount or n:
                raise ValueError()
        else:
            rows.append(row(r))
    if len(currencies) != 1:
        raise ValueError()
    result = describe(rows, info)
    info = result["info"]
    result["currency"] = currencies.pop()
    if positions or sales:
        info.setdefault("kind", "Investment")
        if info["kind"] != "Investment" or schedule:
            raise ValueError()
        info["holdings"] = positions
        if sales:
            info["sales"] = sales
        info["snapshotOnly"] = not rows
    if schedule or "apr" in info or "months" in info:
        if info.get("kind") not in (None, "Mortgage", "Loan") or (
            schedule and any(k in info for k in ("apr", "months", "due", "payment"))
        ):
            raise ValueError()
    if schedule:
        info["installments"] = schedule
    if balance_only and (
        rows or schedule or positions or info.get("kind") not in ("Mortgage", "Loan")
    ):
        raise ValueError()
    if not rows and not (positions or sales or schedule or balance_only):
        raise ValueError()
    return result


def describe(rows, info):
    if len(rows) > 10000 or len({r[4] for r in rows}) > 1:
        raise ValueError()
    info = {k: v.strip() for k, v in info.items() if v and v.strip()}
    if any(len(v) > 120 for v in info.values()):
        raise ValueError()
    if "kind" in info:
        kind = info["kind"].replace("_", " ").title()
        if kind not in (
            "Checking",
            "Savings",
            "Cash",
            "Credit Card",
            "Mortgage",
            "Loan",
            "Investment",
        ):
            raise ValueError()
        info["kind"] = kind
    if "remaining_months" in info:
        if not info["remaining_months"].isdigit():
            raise ValueError()
        info["months"] = int(info.pop("remaining_months"))
    for k in ("opening", "closing", "limit", "payment"):
        if k in info:
            info[k] = money(info[k])
    for k in ("start", "end", "due"):
        if k in info:
            info[k] = date.fromisoformat(info[k]).isoformat()
    return dict(rows=rows, info=info)


if __name__ == "__main__":
    import base64
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (384 << 20, 384 << 20))
    data = json.load(sys.stdin)
    raw = base64.b64decode(data["file"], validate=True)
    if raw.startswith(b"%PDF"):
        import pypdf

        pdf = pypdf.PdfReader(io.BytesIO(raw))
        if len(pdf.pages) > 10:
            sys.exit(1)
        raw = "\n".join(page.extract_text() for page in pdf.pages).encode()
    print(json.dumps(statement(raw, data["mapping"])))
