"""High-level client for Tally Prime's XML/HTTP interface.

Enable it in Tally Prime: *F1 Help > Settings > Connectivity > Client/Server
configuration* → "TallyPrime acts as" = Both/Server, port 9000.

Example:
    >>> from tallypy import TallyClient
    >>> tally = TallyClient()                        # localhost:9000
    >>> tally.select_company("Demo Traders Pvt Ltd")
    >>> for led in tally.ledgers(parent="Sundry Debtors"):
    ...     print(led.name, led.closing_balance)
"""

from __future__ import annotations

import re
import socket
import time
import urllib.error
import urllib.request
from datetime import date
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Sequence, Type, TypeVar

from ._config import config
from .errors import TallyConnectionError, TallyError, TallyResponseError, TallyValidationError
from .models import (
    ZERO,
    Bill,
    Company,
    Group,
    Ledger,
    StockItem,
    TrialBalanceRow,
    Voucher,
    VoucherEntry,
)
from .xmlreq import (
    collection_request,
    import_request,
    ledger_message,
    parse_import_result,
    parse_response,
    version_request,
    voucher_message,
)

T = TypeVar("T")
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z0-9]{13}$")


def _decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if len(raw) > 1 and raw[1:2] == b"\x00":  # UTF-16-LE without BOM
        return raw.decode("utf-16-le", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


class TallyClient:
    """Talk to a running Tally Prime instance over HTTP.

    Args:
        host: Default ``localhost`` (from config).
        port: Default ``9000``.
        company: Company name to use for every request (``SVCURRENTCOMPANY``).
        timeout: Socket timeout in seconds.
        retries: Extra attempts on connection errors / HTTP 5xx.
        backoff: Initial seconds to wait between retries (doubles each time).
    """

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        company: Optional[str] = None,
        timeout: Optional[float] = None,
        retries: Optional[int] = None,
        backoff: Optional[float] = None,
    ) -> None:
        conn = config()["connection"]
        self.host = host or conn["host"]
        self.port = int(port or conn["port"])
        self.company = company
        self.timeout = conn["timeout_seconds"] if timeout is None else timeout
        self.retries = conn["retries"] if retries is None else retries
        self.backoff = conn["backoff_seconds"] if backoff is None else backoff
        self._sleep: Callable[[float], None] = time.sleep

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    # ------------------------------------------------------------ transport
    def post(self, xml: str) -> str:
        """POST raw XML to Tally and return the decoded response text, with retries."""
        data = xml.encode(config()["connection"]["encoding"])
        last_exc: Optional[BaseException] = None
        for attempt in range(self.retries + 1):
            req = urllib.request.Request(
                self.url, data=data, headers={"Content-Type": "text/xml; charset=utf-8"}
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return _decode(resp.read())
            except urllib.error.HTTPError as exc:
                if exc.code < 500:
                    raise TallyResponseError(f"HTTP {exc.code} from Tally") from exc
                last_exc = exc
            except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as exc:
                last_exc = exc
            if attempt < self.retries:
                self._sleep(self.backoff * (2 ** attempt))
        raise TallyConnectionError(
            f"Could not reach Tally at {self.url} after {self.retries + 1} attempt(s): {last_exc}. "
            "Is Tally running with the HTTP server enabled on this port?"
        )

    def tally_version(self) -> str:
        """Tally's version string (read-only request), or ``"unknown"`` if not reported.

        Uses the TDL formula in config ``version_formula``; it needs at least one
        company loaded in Tally.
        """
        try:
            root = parse_response(self.post(version_request()))
        except TallyResponseError:
            return "unknown"
        node = root.find(".//TALLYVERSION")
        return (node.text or "").strip() if node is not None and (node.text or "").strip() else "unknown"

    def ping(self) -> bool:
        """``True`` if Tally answers on the configured host/port."""
        try:
            self.list_companies()
            return True
        except TallyError:
            return False

    def _collection(self, object_type: str, cls: Type[T], tag: str, **kw: Any) -> List[T]:
        raw = self.post(collection_request(object_type, company=kw.pop("company", self.company), **kw))
        root = parse_response(raw)
        return [cls.from_xml(e) for e in root.iter(tag)]  # type: ignore[attr-defined]

    # -------------------------------------------------------------- masters
    def list_companies(self) -> List[Company]:
        """Companies currently loaded in Tally."""
        return self._collection("Company", Company, "COMPANY", company=None)

    def select_company(self, name: str) -> Company:
        """Use ``name`` for all later requests. It must be loaded in Tally.

        Raises:
            TallyError: if no loaded company has that name (case-insensitive).
        """
        for comp in self.list_companies():
            if comp.name.lower() == name.strip().lower():
                self.company = comp.name
                return comp
        raise TallyError(f"Company {name!r} is not loaded in Tally")

    def ledgers(self, parent: Optional[str] = None, to_date: Optional[date] = None) -> List[Ledger]:
        """All ledgers (optionally only those directly under group ``parent``).

        ``to_date`` sets the date for closing balances.
        """
        items = self._collection("Ledger", Ledger, "LEDGER", to_date=to_date)
        if parent:
            items = [i for i in items if i.parent.lower() == parent.lower()]
        return items

    def groups(self) -> List[Group]:
        return self._collection("Group", Group, "GROUP")

    def stock_items(self) -> List[StockItem]:
        return self._collection("StockItem", StockItem, "STOCKITEM")

    # ---------------------------------------------------------- transactions
    def vouchers(
        self,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        voucher_type: Optional[str] = None,
    ) -> List[Voucher]:
        """Vouchers between two dates (inclusive), optionally of one type."""
        items = self._collection("Voucher", Voucher, "VOUCHER", from_date=from_date, to_date=to_date)
        if voucher_type:
            items = [v for v in items if v.voucher_type.lower() == voucher_type.lower()]
        return items

    def day_book(self, day: date, to_date: Optional[date] = None) -> List[Voucher]:
        """Vouchers for one day (or a range ``day``..``to_date``), sorted by date then number."""
        items = self.vouchers(day, to_date or day)
        return sorted(items, key=lambda v: (v.date or date.min, v.number))

    def trial_balance(self, from_date: Optional[date] = None, to_date: Optional[date] = None) -> List[TrialBalanceRow]:
        """Ledger-wise trial balance from closing balances as on ``to_date``.

        Rows with zero balance are omitted. Use :func:`trial_balance_totals` to
        check that debits equal credits.
        """
        ledgers = self._collection("Ledger", Ledger, "LEDGER", from_date=from_date, to_date=to_date)
        rows = []
        for led in ledgers:
            cb = led.closing_balance
            if cb == 0:
                continue
            rows.append(TrialBalanceRow(led.name, led.parent, debit=-cb if cb < 0 else ZERO,
                                        credit=cb if cb > 0 else ZERO))
        return rows

    def outstanding_bills(
        self,
        party: Optional[str] = None,
        receivable: Optional[bool] = None,
        to_date: Optional[date] = None,
    ) -> List[Bill]:
        """Pending bills (bill-wise). ``receivable=True`` -> debtors only, ``False`` -> creditors."""
        bills = self._collection("Bill", Bill, "BILL", to_date=to_date)
        bills = [b for b in bills if b.amount != 0]
        if party:
            bills = [b for b in bills if b.party.lower() == party.lower()]
        if receivable is not None:
            bills = [b for b in bills if b.is_receivable == receivable]
        return bills

    # ---------------------------------------------------------------- writes
    def create_ledger(
        self,
        name: str,
        parent: str,
        opening_balance: Any = 0,
        gstin: str = "",
        state: str = "",
        check_parent: bool = True,
    ) -> Dict[str, int]:
        """Create a ledger master. ``opening_balance`` uses Tally sign (negative = Dr).

        Raises:
            TallyValidationError: bad name/parent/GSTIN (checked before sending).
            TallyImportError: Tally rejected the ledger.
        """
        name, parent = (name or "").strip(), (parent or "").strip()
        if not name:
            raise TallyValidationError("Ledger name is required")
        if not parent:
            raise TallyValidationError("Parent group is required")
        if gstin and not GSTIN_RE.match(gstin.strip().upper()):
            raise TallyValidationError(f"GSTIN {gstin!r} is not 15 characters of the right shape")
        try:
            ob = Decimal(str(opening_balance))
        except Exception:
            raise TallyValidationError(f"Opening balance {opening_balance!r} is not a number") from None
        if check_parent:
            names = {g.name.lower() for g in self.groups()}
            if parent.lower() not in names:
                raise TallyValidationError(f"Group {parent!r} does not exist in Tally")
        xml = import_request("All Masters", [ledger_message(name, parent, ob, gstin.strip().upper(), state)], self.company)
        raw = self.post(xml)
        return parse_import_result(parse_response(raw), raw)

    @staticmethod
    def validate_voucher(voucher: Voucher, known_ledgers: Optional[Sequence[str]] = None) -> List[str]:
        """Return a list of problems (empty list = OK)."""
        problems: List[str] = []
        if voucher.date is None:
            problems.append("Voucher date is required")
        if not voucher.voucher_type.strip():
            problems.append("Voucher type is required")
        if len(voucher.entries) < 2:
            problems.append("A voucher needs at least two ledger entries")
        for e in voucher.entries:
            if not e.ledger.strip():
                problems.append("Ledger name missing in an entry")
            if e.amount <= 0:
                problems.append(f"Amount for {e.ledger!r} must be positive (use is_debit for Dr/Cr)")
        dr = sum((e.amount for e in voucher.entries if e.is_debit), ZERO)
        cr = sum((e.amount for e in voucher.entries if not e.is_debit), ZERO)
        if dr != cr:
            problems.append(f"Debit total {dr} does not equal credit total {cr}")
        if known_ledgers is not None:
            known = {k.lower() for k in known_ledgers}
            for e in voucher.entries:
                if e.ledger.strip() and e.ledger.lower() not in known:
                    problems.append(f"Ledger {e.ledger!r} does not exist in Tally")
        return problems

    def post_voucher(self, voucher: Voucher, check_ledgers: bool = True) -> Dict[str, int]:
        """Validate and post a voucher.

        Raises:
            TallyValidationError: with all problems found locally.
            TallyImportError: Tally rejected the voucher.
        """
        known = [led.name for led in self.ledgers()] if check_ledgers else None
        problems = self.validate_voucher(voucher, known)
        if problems:
            raise TallyValidationError("; ".join(problems))
        raw = self.post(import_request("Vouchers", [voucher_message(voucher)], self.company))
        return parse_import_result(parse_response(raw), raw)


def trial_balance_totals(rows: Sequence[TrialBalanceRow]) -> Dict[str, Decimal]:
    """``{"debit": ..., "credit": ..., "difference": ...}`` for trial-balance rows."""
    dr = sum((r.debit for r in rows), ZERO)
    cr = sum((r.credit for r in rows), ZERO)
    return {"debit": dr, "credit": cr, "difference": dr - cr}


def make_voucher(
    voucher_type: str,
    on: date,
    debits: Dict[str, Any],
    credits: Dict[str, Any],
    number: str = "",
    party: str = "",
    narration: str = "",
) -> Voucher:
    """Convenience builder: ``make_voucher("Sales", d, {"ABC": 1180}, {"Sales": 1000, "CGST": 90, "SGST": 90})``."""
    entries = [VoucherEntry.debit(k, v) for k, v in debits.items()]
    entries += [VoucherEntry.credit(k, v) for k, v in credits.items()]
    return Voucher(on, voucher_type, number, party, narration, entries)
