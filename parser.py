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
    for r in reader:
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
            )
        }
        if rows and details != info:
            raise ValueError()
        info = details
        rows.append(row(r))
    if not rows:
        raise ValueError()
    return describe(rows, info)


def describe(rows, info):
    if len(rows) > 10000 or len({r[4] for r in rows}) != 1:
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
