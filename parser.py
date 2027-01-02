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
    return read_file(raw, mapping)["rows"]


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


# The installed sandbox grants the worker access to this file only. All readers
# feed the same statement and ledger validation path used for CSV.
class ImportProblem(ValueError):
    pass


def require(condition, code="layout"):
    if not condition:
        raise ImportProblem(code)


def normalized(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())


ALIASES = {
    "date": "date transactiondate trandate transdate txndate postingdate posteddate postdate valuedate posted",
    "description": "description transactiondescription details transactiondetails narration particulars merchant payee memo remarks transactionremarks",
    "amount": "amount transactionamount txnamount netamount signedamount",
    "debit": "debit debits debitamt debitamount withdrawalamount withdrawal withdrawals withdrawalamt moneyout paidout dr",
    "credit": "credit credits creditamt creditamount depositamount deposit deposits depositamt moneyin paidin cr",
    "currency": "currency currencycode ccy",
    "category": "category",
    "id": "id transactionid fitid reference referenceid referencenumber referenceno",
}
DATE = r"(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}(?:[-/.](?:\d{4}|\d{2}))?|(?:\d{1,2}[- ]+[a-zA-Z]{3,9}|[a-zA-Z]{3,9} +\d{1,2})[,]?[- ]+(?:\d{4}|\d{2}))"


def posted(value, options):
    text = value.strip()
    require(re.fullmatch(DATE, text), "date")
    fields = re.split(r"[-/. ,]+", text)
    if len(fields[0]) == 4 and fields[0].isdigit():
        y, m, d = map(int, fields)
    else:
        a, b = fields[:2]
        require(len(fields) == 3 or options.get("year"), "year")
        y = int(fields[2] if len(fields) == 3 else options["year"])
        if len(fields) == 2:
            require(1000 <= y <= 9999, "year")
        if y < 100:
            y += 2000
        if a.isalpha() or b.isalpha():
            name, day = (a, b) if a.isalpha() else (b, a)
            names = "january february march april may june july august september october november december".split()
            matches = [n for n, x in enumerate(names, 1) if name.lower() in (x, x[:3])]
            require(matches, "date")
            m, d = matches[0], int(day)
        else:
            a, b = int(a), int(b)
            order = options.get("order")
            require(order or a > 12 or b > 12 or a == b, "order")
            m, d = (b, a) if order == "DMY" or (not order and a > 12) else (a, b)
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        raise ImportProblem("date") from None


def decimal_text(cents):
    return format(Decimal(cents) / 100, ".2f")


def amount(value, currencies):
    text = value.strip().upper().replace("−", "-")
    for token, currency in [("₹", "INR"), ("INR", "INR"), ("USD", "USD"), ("$", "USD")]:
        if token in text:
            currencies.add(currency)
            text = text.replace(token, "", 1).strip()
    suffix = re.search(r"(CR|DR|[+-])$", text)
    if suffix:
        text = text[: suffix.start()].strip()
    negative = text.startswith("-") or (text.startswith("(") and text.endswith(")"))
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1].strip()
    elif text.startswith(("-", "+")):
        text = text[1:].strip()
    if suffix:
        require(not negative or suffix[1] in ("DR", "-"), "amount")
        negative = suffix[1] in ("DR", "-")
    require(
        re.fullmatch(
            r"(?:\d{1,10}|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d{1,2})?",
            text,
        ),
        "amount",
    )
    value = money(text.replace(",", ""))
    return -value if negative else value


def currency_for(currencies, options):
    if options.get("currency"):
        currencies.add(options["currency"])
    require(currencies, "currency")
    require(len(currencies) == 1 and currencies <= {"USD", "INR"}, "mixed")
    return next(iter(currencies))


def headers(row, mapping):
    fields = [normalized(x) for x in row]
    result = {}
    for name, aliases in ALIASES.items():
        for alias in [normalized(mapping.get(name, "")), *aliases.split()]:
            if alias and alias in fields:
                require(fields.count(alias) == 1, "columns")
                result[name] = fields.index(alias)
                break
    if (
        not {"date", "description"} <= result.keys()
        or not {"amount", "credit", "debit"} & result.keys()
    ):
        return None
    require(len(set(result.values())) == len(result), "columns")
    require(
        not ("amount" in result and ("credit" in result or "debit" in result)),
        "columns",
    )
    return result


def cell_text(value):
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()[:10]
    if isinstance(value, float):
        return format(Decimal(str(value)).normalize(), "f")
    require(isinstance(value, (str, int)) and not isinstance(value, bool), "cells")
    text = str(value).strip()
    require(len(text) <= 2048, "cells")
    return text


def select_sheet(names, options):
    require(0 < len(names) <= 32 and all(0 < len(n) <= 128 for n in names), "sheet")
    if len(names) > 1 and not options.get("sheet"):
        return None
    selected = options.get("sheet") or names[0]
    require(selected in names, "sheet")
    return selected


def excel(raw, mapping, options, table=None):
    table = table or excel_table
    if raw.startswith(b"PK"):
        import mimetypes
        from zipfile import ZipFile

        # Use the standard library MIME table in the worker. Apache configuration
        # and other host files are intentionally outside its read permissions.
        if not mimetypes.inited:
            mimetypes.knownfiles = []
            mimetypes.init(files=[])
        import openpyxl

        with ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            require(
                len(entries) <= 512 and sum(x.file_size for x in entries) <= 24_000_000,
                "size",
            )
            require(
                len({x.filename for x in entries}) == len(entries)
                and "xl/workbook.xml" in archive.namelist(),
                "workbook",
            )
            require(
                not any(
                    x.flag_bits & 1
                    or x.filename.lower().endswith(".bin")
                    or x.filename.startswith("xl/externalLinks/")
                    for x in entries
                ),
                "workbook",
            )
        book = openpyxl.load_workbook(
            io.BytesIO(raw), read_only=True, data_only=False, keep_links=False
        )
        try:
            names = [s.title for s in book.worksheets if s.sheet_state == "visible"]
            name = select_sheet(names, options)
            if name is None:
                return dict(sheets=names)
            sheet = book[name]
            # Ignore inaccurate dimensions. Read actual rows with a hard width cap.
            sheet.reset_dimensions()

            def values():
                for n, row in enumerate(sheet.iter_rows()):
                    require(n < 10100 and len(row) <= 128, "size")
                    require(all(c.data_type not in ("e", "f") for c in row), "cells")
                    yield [cell_text(c.value) for c in row]

            return table(values(), mapping, options)
        finally:
            book.close()
    import xlrd

    book = xlrd.open_workbook(file_contents=raw, on_demand=True, logfile=io.StringIO())
    try:
        names = [
            n
            for i, n in enumerate(book.sheet_names())
            if book.sheet_by_index(i).visibility == 0
        ]
        name = select_sheet(names, options)
        if name is None:
            return dict(sheets=names)
        sheet = book.sheet_by_name(name)
        require(sheet.ncols <= 128 and sheet.nrows <= 10100, "size")

        def legacy_rows():
            for n in range(sheet.nrows):
                row = []
                for c in sheet.row(n):
                    require(
                        c.ctype not in (xlrd.XL_CELL_ERROR, xlrd.XL_CELL_BOOLEAN),
                        "cells",
                    )
                    row.append(
                        cell_text(
                            xlrd.xldate_as_datetime(c.value, book.datemode)
                            if c.ctype == xlrd.XL_CELL_DATE
                            else c.value
                        )
                    )
                yield row

        return table(legacy_rows(), mapping, options)
    finally:
        book.release_resources()


def excel_table(records, mapping, options):
    fields = None
    currencies = set()
    rows = []
    total_chars = 0
    metadata = "institution account_id account_name owner kind start end opening closing status limit payment due apr remaining_months symbol quantity price cost_basis annual_return lot_id acquired proceeds principal interest".split()
    for i, record in enumerate(records):
        if not any(record):
            continue
        if not fields:
            require(i < 50, "columns")
            fields = headers(record, mapping)
            if fields:
                keys = [normalized(x) for x in record]
                extra = {
                    k: keys.index(normalized(k))
                    for k in metadata
                    if normalized(k) in keys
                }
            continue

        def value(j):
            return record[j] if j < len(record) else ""

        row = {k: value(j) for k, j in fields.items()}
        row.update({k: value(j) for k, j in extra.items()})
        total_chars += sum(len(v) for v in row.values())
        require(total_chars <= 3_000_000, "size")
        if row.get("currency"):
            currencies.add(row["currency"].upper())
        special = row.get("category") in (
            "Balance",
            "Holding",
            "Lot",
            "Sale",
            "Installment",
        )
        if not special:
            require(
                len(row["description"]) <= 160 and len(row.get("id", "")) <= 120,
                "cells",
            )
        if row["date"] or not special:
            row["date"] = posted(row["date"], options)
        for key in ("start", "end", "due", "acquired"):
            if row.get(key):
                row[key] = posted(row[key], options)
        for key in ("opening", "closing", "limit", "payment"):
            if row.get(key):
                row[key] = decimal_text(amount(row[key], currencies))
        if "amount" in fields:
            if row["amount"] or not special:
                row["amount"] = decimal_text(amount(row["amount"], currencies))
        else:

            def side(k):
                v = row.pop(k, "")
                return 0 if v in ("", "-") else amount(v, currencies)

            debit, credit = side("debit"), side("credit")
            require(not (debit and credit) and credit >= 0, "amount")
            row["amount"] = decimal_text(credit - abs(debit))
        require(special or (row["description"] and row["amount"] != "0.00"), "layout")
        rows.append(row)
        require(len(rows) <= 10000, "size")
    require(fields and rows, "columns")
    currency = currency_for(currencies, options)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(dict(rows[0], currency=currency)))
    writer.writeheader()
    for row in rows:
        writer.writerow(dict(row, currency=currency))
    return statement(buf.getvalue().encode(), {})


PDF_NUMBER = re.compile(
    r"(?<!\S)(?:\(?[+-]?(?:USD|INR|[$₹])? *[+-]?[\d,]+\.\d\d\)?(?: *[CD]R|[-+])?|-)(?=\s|$)",
    re.I,
)
PDF_DATE = re.compile(r"^\s*(" + DATE + r")\s+")
PDF_LABEL = re.compile(
    r"\b(debits?|credits?|withdrawals?|deposits?|money out|money in|amount|balance)\b",
    re.I,
)


def pdf_header(line):
    keys = {}
    for m in PDF_LABEL.finditer(line):
        label = m[0].lower()
        key = (
            "debit"
            if label.startswith(("deb", "with", "money out"))
            else "credit"
            if label.startswith(("cre", "dep", "money in"))
            else label
        )
        require(key not in keys, "layout")
        keys[key] = (m.start() + m.end()) / 2
    require("amount" in keys or {"debit", "credit"} <= keys.keys())
    require("amount" not in keys or not ({"credit", "debit"} & keys.keys()))
    return keys


def pdf_row(line, columns, currencies, options):
    stamp = PDF_DATE.match(line)
    require(stamp)
    day = posted(stamp[1], options)
    numbers = list(PDF_NUMBER.finditer(line, stamp.end()))
    require(numbers and not line[numbers[-1].end() :].strip())
    # A date and description must be followed by an unambiguous amount block.
    for left, right in zip(numbers, numbers[1:]):
        require(not line[left.end() : right.start()].strip())
    detail = " ".join(line[stamp.end() : numbers[0].start()].split())
    require(detail and len(detail) <= 160)
    require(
        not re.search(r"\b(?:EUR|GBP|CAD|AUD|JPY|CHF|HKD|SGD)$", detail, re.I), "mixed"
    )
    balance = None
    if "balance" in columns:
        require(len(numbers) > 1 and list(columns)[-1] == "balance")
        balance = amount(numbers.pop()[0], currencies)
    if "amount" in columns:
        require(len(numbers) == 1)
        change = amount(numbers[0][0], currencies)
    else:
        order = [k for k in columns if k != "balance"]
        if len(numbers) == 2:
            values = {
                k: 0 if m[0].strip() == "-" else amount(m[0], currencies)
                for k, m in zip(order, numbers)
            }
            require(
                not (values["credit"] and values["debit"]) and values["credit"] >= 0
            )
            change = values["credit"] - abs(values["debit"])
        else:
            # Blank debit/credit cells are only distinguishable in aligned tables.
            require(len(numbers) == 1)
            m = numbers[0]
            center = m.end() - len(m[0].strip()) / 2
            gap = abs(columns["debit"] - columns["credit"])
            nearest = min(order, key=lambda k: abs(center - columns[k]))
            require(
                gap >= 8 and abs(center - columns[nearest]) < gap * 0.45, "alignment"
            )
            value = amount(m[0], currencies)
            require(nearest == "debit" or value >= 0, "alignment")
            change = -abs(value) if nearest == "debit" else value
    require(change != 0, "amount")
    return [day, detail, change, "Review", "", ""], balance


def pdf_pages(raw, options):
    import pypdf

    pdf = pypdf.PdfReader(io.BytesIO(raw))
    if pdf.is_encrypted:
        require(pdf.decrypt(options.get("password", "")), "password")
    require(0 < len(pdf.pages) <= 30, "size")
    pages = []
    for page in pdf.pages:
        text = page.extract_text(
            extraction_mode="layout", layout_mode_space_vertically=False
        )
        require(text.strip(), "scan")
        require(len(text) <= 250000, "size")
        pages.append(text)
    return pages


def pdf_statement(raw, mapping, options):
    pages = pdf_pages(raw, options)
    # Also accept an actual CSV table printed to PDF.
    lines = [x.strip() for text in pages for x in text.splitlines() if x.strip()]
    if lines[0].count(",") >= 2 and mapping.get("date", "date") in lines[0].split(","):
        return statement("\n".join(lines).encode(), mapping)
    currencies = set()
    rows = []
    columns = None
    balances = []
    info = {}
    for text in pages:
        count = len(rows)
        for line in text.splitlines():
            if not line.strip():
                continue
            require(len(line) <= 4096, "layout")
            if (
                re.search(r"\bdate\b", line, re.I)
                and PDF_LABEL.search(line)
                and not PDF_DATE.match(line)
            ):
                columns = pdf_header(line)
                currencies.update(re.findall(r"\b(?:INR|USD)\b", line.upper()))
                continue
            if re.fullmatch(r"\s*(?:currency\s*[:\-]?\s*)?(USD|INR)\s*", line, re.I):
                currencies.add(line.strip()[-3:].upper())
                continue
            summary = re.fullmatch(
                r"\s*(opening|beginning|ending|closing) +balance\s*:?\s+(.+?)\s*",
                line,
                re.I,
            )
            if summary:
                key = (
                    "opening"
                    if summary[1].lower() in ("opening", "beginning")
                    else "closing"
                )
                v = amount(summary[2], currencies)
                require(info.setdefault(key, v) == v)
                continue
            if PDF_DATE.match(line):
                row, balance = pdf_row(
                    line, columns or {"amount": 0}, currencies, options
                )
                rows.append(row)
                balances.append(balance)
                require(len(rows) <= 10000, "size")
            elif (columns or rows) and (
                PDF_NUMBER.search(line) or re.match(r"^\s*\d{1,4}[-/.]\d", line)
            ):
                require(
                    re.match(
                        r"^\s*(?:total\b|totals\b|subtotal\b|balance (?:forward|brought|carried)\b)",
                        line,
                        re.I,
                    )
                )
        require(len(rows) > count, "layout")
    currency = currency_for(currencies, options)
    for r in rows:
        r[4] = currency
    if any(x is not None for x in balances):
        require(all(x is not None for x in balances), "alignment")
        forward = all(
            balances[i - 1] + rows[i][2] == balances[i] for i in range(1, len(rows))
        )
        reverse = all(
            balances[i] + rows[i - 1][2] == balances[i - 1] for i in range(1, len(rows))
        )
        require(forward or reverse, "alignment")
    return dict(rows=rows, info=info, currency=currency)


# Masking for the optional remote extractor. Identical rules to the extractor service
# (aws repo: services/statement_extractor/contract/redaction-vectors.json):
# Luhn-valid 13-19 digit card numbers, optionally grouped by single spaces or hyphens,
# and any contiguous run of 9+ digits. The last four digits stay readable.
MASK = "•"
CARD = re.compile(r"(?<![\d•])\d(?:[ -]?\d){12,18}(?![\d•])")
LONG_NUMBER = re.compile(r"(?<![\d•])\d{9,}(?![\d•])")
TEXT_LIMIT = 200_000


def luhn(digits):
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def number_spans(text):
    spans = [
        m.span()
        for m in CARD.finditer(text)
        if 13 <= len(re.sub(r"\D", "", m[0])) <= 19 and luhn(re.sub(r"\D", "", m[0]))
    ]
    spans.extend(m.span() for m in LONG_NUMBER.finditer(text))
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def mask(text):
    out, last = [], 0
    for start, end in number_spans(text):
        chunk = text[start:end]
        keep = sum(c.isdigit() for c in chunk) - 4
        seen = 0
        masked = []
        for c in chunk:
            if c.isdigit():
                seen += 1
                masked.append(c if seen > keep else MASK)
            else:
                masked.append(c)
        out.extend([text[last:start], "".join(masked)])
        last = end
    out.append(text[last:])
    return "".join(out)


def unmasked_count(text):
    return len(number_spans(text))


def statement_text(raw, options):
    """Masked plain text of a PDF or spreadsheet for the optional AI extractor.

    Runs in the same sandbox and limits as the readers. CSV and OFX are excluded:
    they already have exact local readers and column mapping.
    """
    require(0 < len(raw) <= 2_000_000, "size")
    if raw.startswith(b"%PDF"):
        text = "\n".join(pdf_pages(raw, options))
    elif raw.startswith((b"PK", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")):

        def as_text(rows, _mapping, _options):
            lines = ["\t".join(c for c in row).rstrip() for row in rows]
            return dict(text="\n".join(x for x in lines if x))

        data = excel(raw, {}, options, table=as_text)
        if "sheets" in data:
            return data
        text = data["text"]
    else:
        raise ImportProblem("layout")
    # Keep column spacing: it is how debit and credit columns are told apart.
    text = "\n".join(line.rstrip() for line in text.splitlines() if line.strip())
    require(text, "scan")
    require(len(text) <= TEXT_LIMIT, "size")
    masked = mask(text)
    require(unmasked_count(masked) == 0, "layout")
    return dict(text=masked)


def read_file(raw, mapping, options=None):
    options = options or {}
    require(0 < len(raw) <= 2_000_000, "size")
    if raw.startswith(b"%PDF"):
        try:
            return pdf_statement(raw, mapping, options)
        except ImportProblem:
            raise
        except Exception:
            raise ImportProblem("layout") from None
    if raw.startswith((b"PK", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")):
        try:
            return excel(raw, mapping, options)
        except ImportProblem:
            raise
        except Exception:
            raise ImportProblem("workbook") from None
    return statement(raw, mapping)


if __name__ == "__main__":
    import base64
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (384 << 20, 384 << 20))
    data = json.load(sys.stdin)
    raw = base64.b64decode(data["file"], validate=True)
    try:
        if data.get("mode") == "text":
            print(json.dumps(statement_text(raw, data.get("options") or {})))
        else:
            print(json.dumps(read_file(raw, data["mapping"], data.get("options"))))
    except ImportProblem as exc:
        print(json.dumps(dict(problem=str(exc))))
