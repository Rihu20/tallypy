"""Plain dataclasses for Tally objects, plus helpers to parse Tally XML values."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

ZERO = Decimal("0")


# ------------------------------------------------------------- value parsing
def parse_amount(text: Optional[str]) -> Decimal:
    """Parse Tally amounts: ``"-1180.00"``, ``"1,180.00 Dr"``, ``"₹ 500 Cr"``.

    Tally convention (XML): debit balances are **negative**. A trailing
    ``Dr`` makes the value negative, ``Cr`` positive. Empty -> 0.
    """
    if text is None:
        return ZERO
    s = str(text).strip()
    if not s:
        return ZERO
    sign = 1
    m = re.search(r"\b(dr|cr)\.?$", s, re.IGNORECASE)
    if m:
        sign = -1 if m.group(1).lower() == "dr" else 1
        s = s[: m.start()].strip()
    # forex amounts look like "$100.00 @ ₹83.00/$ = ₹8300.00" -> keep the base-currency value
    if "=" in s:
        s = s.split("=")[-1]
    s = re.sub(r"[^0-9.\-]", "", s)
    if s in ("", "-", "."):
        return ZERO
    try:
        value = Decimal(s)
    except InvalidOperation:
        return ZERO
    return value * sign if m else value


def parse_quantity(text: Optional[str]) -> "tuple[Decimal, str]":
    """``"10 Nos"`` -> ``(Decimal('10'), 'Nos')``."""
    if not text or not str(text).strip():
        return ZERO, ""
    m = re.match(r"\s*(-?[0-9.,]+)\s*(.*)$", str(text))
    if not m:
        return ZERO, str(text).strip()
    return Decimal(m.group(1).replace(",", "")), m.group(2).strip()


def parse_date(text: Optional[str]) -> Optional[date]:
    """Parse ``20250401``, ``1-Apr-2025``, ``01-04-2025`` or ``2025-04-01``."""
    if not text or not str(text).strip():
        return None
    s = str(text).strip()
    for fmt in ("%Y%m%d", "%d-%b-%Y", "%d-%b-%y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_bool(text: Optional[str]) -> bool:
    return str(text or "").strip().lower() in ("yes", "true", "1")


def child_text(elem: ET.Element, tag: str) -> str:
    """Text of the first direct child named ``tag`` (case-insensitive), or ``""``."""
    tag_u = tag.upper()
    for ch in elem:
        if ch.tag.upper() == tag_u:
            return (ch.text or "").strip()
    return ""


def object_name(elem: ET.Element) -> str:
    """Tally puts names in a ``NAME`` attribute, a ``NAME`` child or ``NAME.LIST/NAME``."""
    if elem.get("NAME"):
        return elem.get("NAME", "").strip()
    direct = child_text(elem, "NAME")
    if direct:
        return direct
    for path in ("NAME.LIST/NAME", "LANGUAGENAME.LIST/NAME.LIST/NAME"):
        found = elem.find(path)
        if found is not None and found.text:
            return found.text.strip()
    return ""


# ------------------------------------------------------------------ models
class _Model:
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)  # type: ignore[call-overload]


@dataclass
class Company(_Model):
    name: str
    starting_from: Optional[date] = None
    books_from: Optional[date] = None
    guid: str = ""

    @classmethod
    def from_xml(cls, e: ET.Element) -> "Company":
        return cls(object_name(e), parse_date(child_text(e, "STARTINGFROM")),
                   parse_date(child_text(e, "BOOKSFROM")), child_text(e, "GUID"))


@dataclass
class Ledger(_Model):
    """A ledger. Balances follow Tally sign: negative = Debit."""

    name: str
    parent: str = ""
    opening_balance: Decimal = ZERO
    closing_balance: Decimal = ZERO
    gstin: str = ""
    state: str = ""
    guid: str = ""

    @property
    def closing_dr_cr(self) -> str:
        return "Dr" if self.closing_balance < 0 else "Cr" if self.closing_balance > 0 else ""

    @classmethod
    def from_xml(cls, e: ET.Element) -> "Ledger":
        gstin, state = gst_details(e)
        return cls(
            object_name(e), child_text(e, "PARENT"),
            parse_amount(child_text(e, "OPENINGBALANCE")),
            parse_amount(child_text(e, "CLOSINGBALANCE")),
            gstin, state, child_text(e, "GUID"),
        )


def _latest(blocks: List[ET.Element]) -> Optional[ET.Element]:
    """The block with the latest APPLICABLEFROM (blocks without a date count as oldest)."""
    if not blocks:
        return None
    return max(blocks, key=lambda b: child_text(b, "APPLICABLEFROM") or "")


def gst_details(e: ET.Element) -> "tuple[str, str]":
    """GSTIN and state of a ledger, for any Tally release.

    Tally Prime 3.0+ keeps GST registration in ``LEDGSTREGDETAILS.LIST`` (one block
    per ``APPLICABLEFROM`` date) and the state in ``LEDMAILINGDETAILS.LIST``. Older
    releases use ``PARTYGSTIN`` and ``LEDSTATENAME``. New tags win; old tags are the fallback.
    """
    reg = _latest([c for c in e if c.tag.upper() == "LEDGSTREGDETAILS.LIST"])
    mail = _latest([c for c in e if c.tag.upper() == "LEDMAILINGDETAILS.LIST"])
    gstin = child_text(reg, "GSTIN") if reg is not None else ""
    state = ""
    if mail is not None:
        state = child_text(mail, "STATE")
    if not state and reg is not None:
        state = child_text(reg, "STATE") or child_text(reg, "PLACEOFSUPPLY")
    return (gstin or child_text(e, "PARTYGSTIN")).upper(), state or child_text(e, "LEDSTATENAME")


@dataclass
class Group(_Model):
    name: str
    parent: str = ""
    is_revenue: bool = False
    is_deemed_positive: bool = False
    affects_gross_profit: bool = False
    guid: str = ""

    @classmethod
    def from_xml(cls, e: ET.Element) -> "Group":
        return cls(object_name(e), child_text(e, "PARENT"),
                   parse_bool(child_text(e, "ISREVENUE")),
                   parse_bool(child_text(e, "ISDEEMEDPOSITIVE")),
                   parse_bool(child_text(e, "AFFECTSGROSSPROFIT")), child_text(e, "GUID"))


@dataclass
class StockItem(_Model):
    name: str
    parent: str = ""
    base_units: str = ""
    opening_quantity: Decimal = ZERO
    opening_value: Decimal = ZERO
    closing_quantity: Decimal = ZERO
    closing_value: Decimal = ZERO
    gst_applicable: str = ""
    guid: str = ""

    @classmethod
    def from_xml(cls, e: ET.Element) -> "StockItem":
        oq, unit = parse_quantity(child_text(e, "OPENINGBALANCE"))
        cq, unit2 = parse_quantity(child_text(e, "CLOSINGBALANCE"))
        return cls(object_name(e), child_text(e, "PARENT"),
                   child_text(e, "BASEUNITS") or unit or unit2, oq,
                   parse_amount(child_text(e, "OPENINGVALUE")), cq,
                   parse_amount(child_text(e, "CLOSINGVALUE")),
                   child_text(e, "GSTAPPLICABLE"), child_text(e, "GUID"))


@dataclass
class VoucherEntry(_Model):
    """One ledger line of a voucher.

    ``amount`` is always positive; ``is_debit`` says Dr or Cr.
    """

    ledger: str
    amount: Decimal
    is_debit: bool

    @classmethod
    def debit(cls, ledger: str, amount: Any) -> "VoucherEntry":
        return cls(ledger, Decimal(str(amount)), True)

    @classmethod
    def credit(cls, ledger: str, amount: Any) -> "VoucherEntry":
        return cls(ledger, Decimal(str(amount)), False)


@dataclass
class Voucher(_Model):
    date: Optional[date]
    voucher_type: str
    number: str = ""
    party: str = ""
    narration: str = ""
    entries: List[VoucherEntry] = field(default_factory=list)
    guid: str = ""

    @property
    def amount(self) -> Decimal:
        """Voucher value = total of debit entries."""
        return sum((e.amount for e in self.entries if e.is_debit), ZERO)

    @classmethod
    def from_xml(cls, e: ET.Element) -> "Voucher":
        entries: List[VoucherEntry] = []
        for le in list(e.iter("ALLLEDGERENTRIES.LIST")) + list(e.iter("LEDGERENTRIES.LIST")):
            name = child_text(le, "LEDGERNAME")
            if not name:
                continue
            amt = parse_amount(child_text(le, "AMOUNT"))
            deemed = child_text(le, "ISDEEMEDPOSITIVE")
            is_debit = parse_bool(deemed) if deemed else amt < 0
            entries.append(VoucherEntry(name, abs(amt), is_debit))
        return cls(
            parse_date(child_text(e, "DATE")),
            child_text(e, "VOUCHERTYPENAME") or e.get("VCHTYPE", ""),
            child_text(e, "VOUCHERNUMBER"), child_text(e, "PARTYLEDGERNAME"),
            child_text(e, "NARRATION"), entries, child_text(e, "GUID"),
        )


@dataclass
class TrialBalanceRow(_Model):
    ledger: str
    group: str
    debit: Decimal = ZERO
    credit: Decimal = ZERO


@dataclass
class Bill(_Model):
    """An outstanding bill (bill-wise detail). ``amount`` negative = receivable (Dr)."""

    name: str
    party: str
    bill_date: Optional[date] = None
    due_date: Optional[date] = None
    amount: Decimal = ZERO

    @property
    def is_receivable(self) -> bool:
        return self.amount < 0

    def overdue_days(self, as_of: Optional[date] = None) -> int:
        """Days past due (0 if not yet due or no due date)."""
        ref = as_of or date.today()
        due = self.due_date or self.bill_date
        if not due:
            return 0
        return max(0, (ref - due).days)

    @classmethod
    def from_xml(cls, e: ET.Element) -> "Bill":
        return cls(object_name(e), child_text(e, "PARENT"),
                   parse_date(child_text(e, "BILLDATE")),
                   parse_date(child_text(e, "BILLDUEDATE")),
                   parse_amount(child_text(e, "CLOSINGBALANCE")))
