"""Small, synthetic bank exports. No household files are used by the tests."""

import io
from datetime import date

import pytest
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from parser import ImportProblem, read_file


def xlsx(*rows, multi=False):
    book = Workbook()
    if multi:
        book.active.title = "Instructions"
        book.create_sheet("Transactions")
    for row in rows:
        book.worksheets[-1].append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def pdf(*pages, password=None):
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/" + k): NameObject("/" + v)
            for k, v in dict(Type="Font", Subtype="Type1", BaseFont="Courier").items()
        }
    )
    for lines in pages:
        page = writer.add_blank_page(width=650, height=800)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        text = "BT /F1 10 Tf 22 750 Td 16 TL\n"
        for line in lines:
            text += "(" + line.replace("(", "\\(").replace(")", "\\)") + ") Tj T*\n"
        stream.set_data((text + "ET").encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    if password:
        writer.encrypt(password, algorithm="AES-256")
    writer.write(out)
    return out.getvalue()


HEADER = "Date         Description          Amount   Balance"
FIRST = "2026-06-01   Coffee shop           -5.25     94.75"
SECOND = "2026-06-02   Payroll               15.25    110.00"


def sample_pdf():
    return pdf(
        ["Currency USD", "Opening balance 100.00", HEADER, FIRST],
        [HEADER, SECOND, "Closing balance 110.00"],
    )


def sample_excel():
    return xlsx(
        ["Checking"],
        ["Posting date", "Narration", "Withdrawal", "Deposit", "Currency"],
        [date(2026, 6, 3), "Book shop", 3.5, None, "USD"],
        [date(2026, 6, 4), "Refund", None, 1, "USD"],
        multi=True,
    )


def test_paged_pdf():
    record = read_file(sample_pdf(), {})
    assert record["info"] == dict(opening=10000, closing=11000)
    assert record["rows"] == [
        ["2026-06-01", "Coffee shop", -525, "Review", "USD", ""],
        ["2026-06-02", "Payroll", 1525, "Review", "USD", ""],
    ]


def test_pdf_password_date_currency():
    raw = pdf(
        ["Date Description Amount", "01/06 Clothing purchase (1,220.51)"],
        password="fixture",
    )
    for opts, err in [
        ({}, "password"),
        ({"password": "bad"}, "password"),
        ({"password": "fixture"}, "year"),
        ({"password": "fixture", "year": "2026"}, "order"),
        ({"password": "fixture", "year": "2026", "order": "DMY"}, "currency"),
    ]:
        with pytest.raises(ImportProblem, match=err):
            read_file(raw, {}, opts)
    row = read_file(
        raw, {}, dict(password="fixture", year="2026", order="DMY", currency="INR")
    )["rows"][0]
    assert row[:5] == ["2026-06-01", "Clothing purchase", -122051, "Review", "INR"]


def test_split_pdf():
    raw = pdf(
        [
            "Date           Details         Debit      Credit      Balance",
            "2026-01-01     Ticket          12.00                    88.00",
            "2026-01-02     Cash                         5.00        93.00",
        ]
    )
    assert [r[2] for r in read_file(raw, {}, dict(currency="USD"))["rows"]] == [
        -1200,
        500,
    ]


def test_no_partial_pdf():
    for raw in [
        pdf([HEADER, FIRST, SECOND.replace("110.00", "111.00")]),
        pdf([FIRST], []),
        pdf([HEADER, FIRST, "2026-06-03   Broken"]),
    ]:
        with pytest.raises(ImportProblem):
            read_file(raw, {}, dict(currency="USD"))


def test_excel():
    raw = sample_excel()
    assert read_file(raw, {})["sheets"] == ["Instructions", "Transactions"]
    record = read_file(raw, {}, dict(sheet="Transactions"))
    assert record["rows"] == [
        ["2026-06-03", "Book shop", -350, "Review", "USD", ""],
        ["2026-06-04", "Refund", 100, "Review", "USD", ""],
    ]


def test_excel_headers_and_balances():
    raw = xlsx(
        [
            "Booked",
            "Payee",
            "Amount",
            "opening",
            "closing",
            "account_name",
            "account_id",
            "institution",
        ],
        [
            "17-Jan-2026",
            "Shop",
            "1,00,000.00 DR",
            "120000.00",
            "20000.00",
            "Everyday",
            "000002",
            "Bank",
        ],
    )
    record = read_file(raw, dict(date="Booked"), dict(currency="INR"))
    assert record["rows"][0][:3] == ["2026-01-17", "Shop", -10000000]
    assert record["info"]["opening"] == 12000000
    assert record["info"]["account_id"] == "000002"


@pytest.mark.parametrize(
    "v,code",
    [("=1+2", "cells"), ("2.123", "amount"), ("1,25", "amount"), ("EUR 5", "amount")],
)
def test_bad_workbook(v, code):
    with pytest.raises(ImportProblem, match=code):
        read_file(
            xlsx(["Date", "Description", "Amount"], ["2026-01-01", "Coffee", v]),
            {},
            dict(currency="USD"),
        )


def test_reject_mixed_and_conflicting():
    with pytest.raises(ImportProblem, match="mixed"):
        read_file(
            xlsx(
                ["Date", "Description", "Amount", "Currency"],
                ["2026-01-02", "A", 3, "USD"],
                ["2026-01-03", "B", 3, "INR"],
            ),
            {},
        )
    with pytest.raises(ImportProblem, match="amount"):
        read_file(
            xlsx(["Date", "Description", "Debit", "Credit"], ["2026-01-02", "X", 3, 5]),
            {},
        )
