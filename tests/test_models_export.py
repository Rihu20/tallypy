from datetime import date
from decimal import Decimal as Dec

import pytest

from tallypy import export_excel, parse_amount, parse_date, parse_quantity, to_dataframe, to_records
from tallypy.xmlreq import collection_request, import_request, ledger_message


@pytest.mark.parametrize(
    "text,expected",
    [
        ("-1180.00", "-1180.00"),
        ("1,180.00 Dr", "-1180.00"),
        ("500 Cr", "500"),
        ("₹ 2,500.50", "2500.50"),
        ("", "0"),
        (None, "0"),
        ("-", "0"),
        ("$100.00 @ ₹83.00/$ = ₹8300.00", "8300.00"),
    ],
)
def test_parse_amount(text, expected):
    assert parse_amount(text) == Dec(expected)


def test_parse_quantity_and_date():
    assert parse_quantity("10 Nos") == (Dec("10"), "Nos")
    assert parse_quantity("1,250.5 Kgs") == (Dec("1250.5"), "Kgs")
    assert parse_quantity("") == (Dec("0"), "")
    assert parse_date("20250401") == date(2025, 4, 1)
    assert parse_date("1-Apr-2025") == date(2025, 4, 1)
    assert parse_date("01-04-2025") == date(2025, 4, 1)
    assert parse_date("garbage") is None
    assert parse_date("") is None


def test_collection_request_shape():
    xml = collection_request("Ledger", company="A & B", from_date=date(2025, 4, 1),
                             to_date=date(2026, 3, 31), filter_formula='$Parent = "Sundry Debtors"')
    assert "<TYPE>Ledger</TYPE>" in xml
    assert "<SVCURRENTCOMPANY>A &amp; B</SVCURRENTCOMPANY>" in xml
    assert "<SVFROMDATE>20250401</SVFROMDATE>" in xml and "<SVTODATE>20260331</SVTODATE>" in xml
    assert "CLOSINGBALANCE" in xml and "FILTERS" in xml


def test_import_request_escapes():
    xml = import_request("All Masters", [ledger_message('Tom "&" Co', "Sundry Debtors", Dec("0"))], None)
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml)  # must be well-formed
    led = root.find(".//LEDGER")
    assert led.get("NAME") == 'Tom "&" Co'
    assert led.findtext("NAME.LIST/NAME") == 'Tom "&" Co'
    assert "<REPORTNAME>All Masters</REPORTNAME>" in xml


def test_dataframe_and_excel(tally, tmp_path):
    from openpyxl import load_workbook

    leds = tally.ledgers()
    df = to_dataframe(leds)
    assert len(df) == 10 and "closing_balance" in df.columns
    assert df.loc[df["name"] == "Cash", "closing_balance"].iloc[0] == -50000.0

    vouchers = tally.vouchers()
    vrows = to_records(vouchers)
    assert len(vrows) == 9  # 4 + 3 + 2 ledger entries
    assert {"ledger", "debit", "credit"} <= set(vrows[0])

    out = export_excel(tmp_path / "tally.xlsx", {"Ledgers": leds, "Vouchers": vouchers,
                                                 "Trial Balance": tally.trial_balance(), "Empty": []})
    wb = load_workbook(out)
    assert wb.sheetnames == ["Ledgers", "Vouchers", "Trial Balance", "Empty"]
    assert wb["Ledgers"].max_row == 11
    assert wb["Empty"]["A1"].value == "(no data)"
