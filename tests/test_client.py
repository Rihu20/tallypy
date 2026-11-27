from datetime import date
from decimal import Decimal as Dec

import pytest

from tallypy import (
    TallyClient,
    TallyConnectionError,
    TallyError,
    TallyImportError,
    TallyResponseError,
    TallyValidationError,
    Voucher,
    VoucherEntry,
    make_voucher,
    trial_balance_totals,
)
from tallypy.mock import DEMO_COMPANY


# ------------------------------------------------------------- companies
def test_list_and_select_company(server):
    t = TallyClient(port=server.port)
    comps = t.list_companies()
    assert [c.name for c in comps] == [DEMO_COMPANY]
    assert comps[0].books_from == date(2025, 4, 1)
    t.select_company("demo traders pvt ltd")
    assert t.company == DEMO_COMPANY
    with pytest.raises(TallyError):
        t.select_company("Nope Ltd")


def test_ping(server, tally):
    assert tally.ping()
    assert not TallyClient(port=1, retries=0, timeout=0.5).ping()


def test_unknown_company_is_an_error(server):
    t = TallyClient(port=server.port, company="Ghost Co")
    with pytest.raises(TallyResponseError, match="SVCurrentCompany"):
        t.ledgers()


# --------------------------------------------------------------- masters
def test_ledgers_and_filter(tally):
    leds = tally.ledgers()
    assert len(leds) == 10
    debtors = tally.ledgers(parent="Sundry Debtors")
    assert [l.name for l in debtors] == ["ABC Retail"]
    abc = debtors[0]
    assert abc.closing_balance == Dec("-5800.00")  # Dr 11800 - Cr 6000
    assert abc.closing_dr_cr == "Dr"
    assert abc.gstin == "27AAPFU0939F1ZV"


def test_ledger_closing_as_of_date(tally):
    abc = tally.ledgers(parent="Sundry Debtors", to_date=date(2025, 4, 10))[0]
    assert abc.closing_balance == Dec("-11800.00")


def test_groups_and_stock(tally):
    groups = tally.groups()
    assert any(g.name == "Sales Accounts" and g.is_revenue for g in groups)
    items = tally.stock_items()
    assert items[0].name == "Widget A"
    assert items[0].opening_quantity == Dec("100") and items[0].base_units == "Nos"
    assert items[0].closing_value == Dec("40000.00")


# ----------------------------------------------------------- transactions
def test_vouchers_range_and_type(tally):
    all_v = tally.vouchers(date(2025, 4, 1), date(2025, 4, 30))
    assert len(all_v) == 3
    sale = tally.vouchers(voucher_type="sales")[0]
    assert sale.number == "INV-001" and sale.amount == Dec("11800.00")
    assert sale.entries[0] == VoucherEntry("ABC Retail", Dec("11800.00"), True)
    assert len(tally.vouchers(date(2025, 4, 6), date(2025, 4, 15))) == 1


def test_day_book(tally):
    vs = tally.day_book(date(2025, 4, 20))
    assert [v.voucher_type for v in vs] == ["Receipt"]
    assert tally.day_book(date(2025, 4, 21)) == []


def test_trial_balance_balances(tally):
    rows = tally.trial_balance(to_date=date(2025, 4, 30))
    totals = trial_balance_totals(rows)
    assert totals["difference"] == 0
    # Dr: Cash 50000 + HDFC 206000 + ABC 5800 + Purchase 5000 + Input IGST 900
    assert totals["debit"] == totals["credit"] == Dec("267700.00")
    cash = next(r for r in rows if r.ledger == "Cash")
    assert cash.debit == Dec("50000.00") and cash.credit == 0


def test_outstanding_bills(tally):
    bills = tally.outstanding_bills()
    assert len(bills) == 2
    rec = tally.outstanding_bills(receivable=True)
    assert [b.name for b in rec] == ["INV-001"]
    assert rec[0].overdue_days(date(2025, 5, 15)) == 10
    assert rec[0].overdue_days(date(2025, 5, 1)) == 0
    assert tally.outstanding_bills(party="XYZ Suppliers")[0].amount == Dec("5900.00")
    assert tally.outstanding_bills(receivable=False)[0].is_receivable is False


# --------------------------------------------------------------- writes
def test_create_ledger_roundtrip(tally, server):
    res = tally.create_ledger("New Customer", "Sundry Debtors", opening_balance="-1000", gstin="27aapfu0939f1zv")
    assert res["created"] == 1
    assert "<PARTYGSTIN>27AAPFU0939F1ZV</PARTYGSTIN>" in server.requests[-1]
    new = [l for l in tally.ledgers() if l.name == "New Customer"][0]
    assert new.opening_balance == Dec("-1000.00")


@pytest.mark.parametrize(
    "kwargs,msg",
    [
        ({"name": "", "parent": "Sundry Debtors"}, "name"),
        ({"name": "X", "parent": ""}, "Parent"),
        ({"name": "X", "parent": "No Such Group"}, "does not exist"),
        ({"name": "X", "parent": "Sundry Debtors", "gstin": "123"}, "GSTIN"),
        ({"name": "X", "parent": "Sundry Debtors", "opening_balance": "abc"}, "number"),
    ],
)
def test_create_ledger_validation(tally, kwargs, msg):
    with pytest.raises(TallyValidationError, match=msg):
        tally.create_ledger(**kwargs)


def test_create_duplicate_ledger_tally_error(tally):
    with pytest.raises(TallyImportError, match="already exists"):
        tally.create_ledger("Cash", "Cash-in-Hand", check_parent=False)


def test_post_voucher_roundtrip(tally, server):
    v = make_voucher("Sales", date(2025, 4, 25), {"ABC Retail": 1180},
                     {"Sales": 1000, "Output CGST": 90, "Output SGST": 90},
                     number="INV-002", party="ABC Retail", narration="Test & check")
    res = tally.post_voucher(v)
    assert res["created"] == 1
    sent = server.requests[-1]
    assert "<AMOUNT>-1180.00</AMOUNT>" in sent and "<ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>" in sent
    assert "Test &amp; check" in sent
    assert len(tally.day_book(date(2025, 4, 25))) == 1


def test_post_voucher_local_validation(tally):
    bad = make_voucher("Journal", date(2025, 4, 1), {"Cash": 100}, {"Capital": 90})
    with pytest.raises(TallyValidationError, match="does not equal"):
        tally.post_voucher(bad)
    unknown = make_voucher("Journal", date(2025, 4, 1), {"Ghost": 100}, {"Capital": 100})
    with pytest.raises(TallyValidationError, match="Ghost"):
        tally.post_voucher(unknown)


def test_validate_voucher_collects_all_problems():
    v = Voucher(None, "", entries=[VoucherEntry("", Dec("-5"), True)])
    problems = TallyClient.validate_voucher(v)
    assert len(problems) >= 4


def test_post_voucher_tally_rejects_when_unchecked(tally):
    v = make_voucher("Journal", date(2025, 4, 1), {"Ghost": 100}, {"Capital": 100})
    with pytest.raises(TallyImportError, match="does not exist"):
        tally.post_voucher(v, check_ledgers=False)


# --------------------------------------------------- errors and retries
def test_retries_then_success(tally, server):
    server.fail_next = 2
    assert len(tally.ledgers()) == 10
    assert len(server.requests) == 3


def test_retries_exhausted(tally, server):
    server.fail_next = 5
    with pytest.raises(TallyConnectionError, match="3 attempt"):
        tally.ledgers()


def test_connection_refused():
    t = TallyClient(port=1, retries=1, backoff=0, timeout=0.5)
    t._sleep = lambda s: None
    with pytest.raises(TallyConnectionError, match="Is Tally running"):
        t.list_companies()


@pytest.mark.parametrize(
    "raw,msg",
    [
        ("", "Empty"),
        ("Unknown Request, cannot be processed", "Unknown Request"),
        ("<RESPONSE>Unknown Request, cannot be processed</RESPONSE>", "Unknown Request"),
        ("<ENVELOPE><BODY><DATA><LINEERROR>Could not find Report 'X'!</LINEERROR></DATA></BODY></ENVELOPE>", "Could not find"),
        ("<ENVELOPE><unclosed>", "parse"),
    ],
)
def test_error_responses(tally, server, raw, msg):
    server.raw_response = raw
    with pytest.raises(TallyResponseError, match=msg):
        tally.ledgers()


def test_control_characters_are_cleaned(tally, server):
    server.raw_response = (
        "<ENVELOPE><BODY><DATA><COLLECTION><LEDGER NAME=\"Odd&#4; Name\"><PARENT>Cash-in-Hand</PARENT>"
        "<CLOSINGBALANCE>-1.00</CLOSINGBALANCE></LEDGER></COLLECTION></DATA></BODY></ENVELOPE>"
    )
    leds = tally.ledgers()
    assert leds[0].name == "Odd Name"
