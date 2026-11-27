"""A tiny in-memory imitation of Tally's XML HTTP server, for tests and demos.

It understands the requests that :class:`tallypy.TallyClient` sends: TDL
collection exports (Company, Ledger, Group, StockItem, Voucher, Bill) and
Import Data for ledgers and vouchers. It is NOT a full Tally emulator.

Example:
    >>> from tallypy.mock import MockTallyServer
    >>> with MockTallyServer() as server:
    ...     tally = TallyClient(port=server.port, company="Demo Traders Pvt Ltd")
    ...     print(len(tally.ledgers()))
"""

from __future__ import annotations

import threading
import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape, quoteattr

DEMO_COMPANY = "Demo Traders Pvt Ltd"


def _d(s: str) -> date:
    return datetime.strptime(s, "%Y%m%d").date()


def demo_data() -> Dict[str, Any]:
    """Fresh demo data set. Amounts use Tally sign: negative = Debit."""
    return {
        "companies": [{"name": DEMO_COMPANY, "starting_from": "20250401", "books_from": "20250401"}],
        "groups": [
            {"name": n, "parent": p, "is_revenue": r}
            for n, p, r in [
                ("Capital Account", "", "No"), ("Current Assets", "", "No"),
                ("Current Liabilities", "", "No"), ("Sundry Debtors", "Current Assets", "No"),
                ("Sundry Creditors", "Current Liabilities", "No"), ("Bank Accounts", "Current Assets", "No"),
                ("Cash-in-Hand", "Current Assets", "No"), ("Duties & Taxes", "Current Liabilities", "No"),
                ("Sales Accounts", "", "Yes"), ("Purchase Accounts", "", "Yes"),
                ("Indirect Expenses", "", "Yes"),
            ]
        ],
        "ledgers": [
            {"name": "Cash", "parent": "Cash-in-Hand", "opening": "-50000.00"},
            {"name": "HDFC Bank", "parent": "Bank Accounts", "opening": "-200000.00"},
            {"name": "Capital", "parent": "Capital Account", "opening": "250000.00"},
            {"name": "ABC Retail", "parent": "Sundry Debtors", "opening": "0", "gstin": "27AAPFU0939F1ZV",
             "state": "Maharashtra", "gst_format": "legacy"},
            {"name": "XYZ Suppliers", "parent": "Sundry Creditors", "opening": "0", "gstin": "29AAPFU0939F1ZR",
             "state": "Karnataka", "gst_format": "prime3"},
            {"name": "Sales", "parent": "Sales Accounts", "opening": "0"},
            {"name": "Purchase", "parent": "Purchase Accounts", "opening": "0"},
            {"name": "Output CGST", "parent": "Duties & Taxes", "opening": "0"},
            {"name": "Output SGST", "parent": "Duties & Taxes", "opening": "0"},
            {"name": "Input IGST", "parent": "Duties & Taxes", "opening": "0"},
        ],
        "stock_items": [
            {"name": "Widget A", "parent": "Finished Goods", "units": "Nos",
             "opening": "100 Nos", "opening_value": "50000.00", "closing": "80 Nos", "closing_value": "40000.00"},
        ],
        "vouchers": [
            {"date": "20250405", "type": "Sales", "number": "INV-001", "party": "ABC Retail",
             "narration": "Goods sold", "entries": [("ABC Retail", True, "11800.00"), ("Sales", False, "10000.00"),
                                                    ("Output CGST", False, "900.00"), ("Output SGST", False, "900.00")]},
            {"date": "20250410", "type": "Purchase", "number": "P-778", "party": "XYZ Suppliers",
             "narration": "Goods bought", "entries": [("Purchase", True, "5000.00"), ("Input IGST", True, "900.00"),
                                                      ("XYZ Suppliers", False, "5900.00")]},
            {"date": "20250420", "type": "Receipt", "number": "R-1", "party": "ABC Retail",
             "narration": "Part payment", "entries": [("HDFC Bank", True, "6000.00"), ("ABC Retail", False, "6000.00")]},
        ],
        "bills": [
            {"name": "INV-001", "party": "ABC Retail", "date": "20250405", "due": "20250505", "balance": "-5800.00"},
            {"name": "P-778", "party": "XYZ Suppliers", "date": "20250410", "due": "20250510", "balance": "5900.00"},
        ],
    }


class MockTallyServer:
    """Run a fake Tally on ``127.0.0.1`` (random free port by default).

    Attributes:
        data: The in-memory data set (see :func:`demo_data`); edit it freely.
        requests: Raw XML bodies received, for assertions in tests.
        fail_next: Number of upcoming requests to answer with HTTP 503.
        raw_response: If set, returned verbatim for the next request.
    """

    def __init__(self, port: int = 0, data: Optional[Dict[str, Any]] = None, gst_format: str = "mixed",
                 version: str = "TallyPrime Mock 5.0") -> None:
        """``gst_format``: how ledger GST details are exported - ``mixed`` (each ledger's own
        ``gst_format``, legacy by default), ``legacy`` (PARTYGSTIN/LEDSTATENAME),
        ``prime3`` (LEDGSTREGDETAILS.LIST/LEDMAILINGDETAILS.LIST) or ``both``."""
        if gst_format not in ("mixed", "legacy", "prime3", "both"):
            raise ValueError("gst_format must be mixed, legacy, prime3 or both")
        self.gst_format = gst_format
        self.version = version
        self.data = data or demo_data()
        self.requests: List[str] = []
        self.fail_next = 0
        self.raw_response: Optional[str] = None
        self._lock = threading.Lock()
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length).decode("utf-8", errors="replace")
                status, reply = server.handle(body)
                payload = reply.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/xml; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args: Any) -> None:  # silence
                pass

        self._httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    # ------------------------------------------------------------ lifecycle
    @property
    def port(self) -> int:
        return self._httpd.server_address[1]

    def start(self) -> "MockTallyServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()

    def __enter__(self) -> "MockTallyServer":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    # -------------------------------------------------------------- routing
    def handle(self, body: str) -> "tuple[int, str]":
        with self._lock:
            self.requests.append(body)
            if self.fail_next > 0:
                self.fail_next -= 1
                return 503, "Service Unavailable"
            if self.raw_response is not None:
                reply, self.raw_response = self.raw_response, None
                return 200, reply
            try:
                root = ET.fromstring(body)
            except ET.ParseError:
                return 200, "<RESPONSE>Unknown Request, cannot be processed</RESPONSE>"
            request = (root.findtext("HEADER/TALLYREQUEST") or "").strip().lower()
            company = (root.findtext(".//SVCURRENTCOMPANY") or "").strip()
            if company and company not in [c["name"] for c in self.data["companies"]]:
                return 200, self._error(f"Could not set 'SVCurrentCompany' to '{company}'")
            if request == "export":
                return 200, self._export(root)
            if request in ("import data", "import"):
                return 200, self._import(root)
            return 200, "<RESPONSE>Unknown Request, cannot be processed</RESPONSE>"

    @staticmethod
    def _error(msg: str) -> str:
        return (
            "<ENVELOPE><HEADER><VERSION>1</VERSION><STATUS>0</STATUS></HEADER>"
            f"<BODY><DATA><LINEERROR>{escape(msg)}</LINEERROR></DATA></BODY></ENVELOPE>"
        )

    # --------------------------------------------------------------- export
    def _closing(self, ledger: str, to: Optional[date]) -> Decimal:
        led = next(lg for lg in self.data["ledgers"] if lg["name"] == ledger)
        bal = Decimal(led["opening"])
        for v in self.data["vouchers"]:
            if to and _d(v["date"]) > to:
                continue
            for name, is_debit, amt in v["entries"]:
                if name == ledger:
                    bal += -Decimal(amt) if is_debit else Decimal(amt)
        return bal

    def _gst_xml(self, lg: Dict[str, Any]) -> str:
        fmt = lg.get("gst_format", "legacy") if self.gst_format == "mixed" else self.gst_format
        gstin, state = escape(lg.get("gstin", "")), escape(lg.get("state", ""))
        out = ""
        if fmt in ("legacy", "both"):
            out += f"<PARTYGSTIN>{gstin}</PARTYGSTIN><LEDSTATENAME>{state}</LEDSTATENAME>"
        if fmt in ("prime3", "both") and (gstin or state):
            out += (
                # an older registration block first, to check the latest one is used
                "<LEDGSTREGDETAILS.LIST><APPLICABLEFROM>20170701</APPLICABLEFROM>"
                "<GSTREGISTRATIONTYPE>Unregistered</GSTREGISTRATIONTYPE><GSTIN></GSTIN></LEDGSTREGDETAILS.LIST>"
                f"<LEDGSTREGDETAILS.LIST><APPLICABLEFROM>20200401</APPLICABLEFROM>"
                f"<GSTREGISTRATIONTYPE>Regular</GSTREGISTRATIONTYPE><GSTIN>{gstin}</GSTIN></LEDGSTREGDETAILS.LIST>"
                f"<LEDMAILINGDETAILS.LIST><APPLICABLEFROM>20170701</APPLICABLEFROM><STATE>{state}</STATE>"
                "</LEDMAILINGDETAILS.LIST>"
            )
        return out

    def _export(self, root: ET.Element) -> str:
        otype = (root.findtext(".//COLLECTION/TYPE") or "").strip().lower()
        f = root.findtext(".//SVFROMDATE")
        t = root.findtext(".//SVTODATE")
        frm = _d(f) if f else None
        to = _d(t) if t else None
        out: List[str] = []
        if otype == "company":
            wants_version = "TALLYVERSION" in (root.findtext(".//COLLECTION/COMPUTE") or "")
            for c in self.data["companies"]:
                ver = f"<TALLYVERSION>{escape(self.version)}</TALLYVERSION>" if wants_version else ""
                out.append(f"<COMPANY NAME={quoteattr(c['name'])}><STARTINGFROM>{c['starting_from']}</STARTINGFROM>"
                           f"<BOOKSFROM>{c['books_from']}</BOOKSFROM>{ver}</COMPANY>")
        elif otype == "group":
            for g in self.data["groups"]:
                out.append(f"<GROUP NAME={quoteattr(g['name'])}><PARENT>{escape(g['parent'])}</PARENT>"
                           f"<ISREVENUE>{g['is_revenue']}</ISREVENUE></GROUP>")
        elif otype == "ledger":
            for lg in self.data["ledgers"]:
                out.append(
                    f"<LEDGER NAME={quoteattr(lg['name'])}><PARENT>{escape(lg['parent'])}</PARENT>"
                    f"<OPENINGBALANCE>{lg['opening']}</OPENINGBALANCE>"
                    f"<CLOSINGBALANCE>{self._closing(lg['name'], to):.2f}</CLOSINGBALANCE>"
                    f"{self._gst_xml(lg)}</LEDGER>"
                )
        elif otype == "stockitem":
            for s in self.data["stock_items"]:
                out.append(
                    f"<STOCKITEM NAME={quoteattr(s['name'])}><PARENT>{escape(s['parent'])}</PARENT>"
                    f"<BASEUNITS>{s['units']}</BASEUNITS><OPENINGBALANCE>{s['opening']}</OPENINGBALANCE>"
                    f"<OPENINGVALUE>{s['opening_value']}</OPENINGVALUE><CLOSINGBALANCE>{s['closing']}</CLOSINGBALANCE>"
                    f"<CLOSINGVALUE>{s['closing_value']}</CLOSINGVALUE></STOCKITEM>"
                )
        elif otype == "voucher":
            for v in self.data["vouchers"]:
                d = _d(v["date"])
                if (frm and d < frm) or (to and d > to):
                    continue
                lines = "".join(
                    f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>{escape(n)}</LEDGERNAME>"
                    f"<ISDEEMEDPOSITIVE>{'Yes' if dr else 'No'}</ISDEEMEDPOSITIVE>"
                    f"<AMOUNT>{'-' if dr else ''}{a}</AMOUNT></ALLLEDGERENTRIES.LIST>"
                    for n, dr, a in v["entries"]
                )
                out.append(
                    f"<VOUCHER VCHTYPE={quoteattr(v['type'])}><DATE>{v['date']}</DATE>"
                    f"<VOUCHERTYPENAME>{escape(v['type'])}</VOUCHERTYPENAME>"
                    f"<VOUCHERNUMBER>{escape(v['number'])}</VOUCHERNUMBER>"
                    f"<PARTYLEDGERNAME>{escape(v['party'])}</PARTYLEDGERNAME>"
                    f"<NARRATION>{escape(v['narration'])}</NARRATION>{lines}</VOUCHER>"
                )
        elif otype == "bill":
            for b in self.data["bills"]:
                out.append(
                    f"<BILL NAME={quoteattr(b['name'])}><PARENT>{escape(b['party'])}</PARENT>"
                    f"<BILLDATE>{b['date']}</BILLDATE><BILLDUEDATE>{b['due']}</BILLDUEDATE>"
                    f"<CLOSINGBALANCE>{b['balance']}</CLOSINGBALANCE></BILL>"
                )
        else:
            return self._error(f"Could not find Collection type '{otype}'")
        return (
            "<ENVELOPE><HEADER><VERSION>1</VERSION><STATUS>1</STATUS></HEADER>"
            "<BODY><DESC></DESC><DATA><COLLECTION>" + "".join(out) + "</COLLECTION></DATA></BODY></ENVELOPE>"
        )

    # --------------------------------------------------------------- import
    def _import(self, root: ET.Element) -> str:
        created, errors = 0, []
        ledger_names = {lg["name"].lower() for lg in self.data["ledgers"]}
        group_names = {g["name"].lower() for g in self.data["groups"]}
        for msg in root.iter("TALLYMESSAGE"):
            for obj in msg:
                tag = obj.tag.upper()
                if tag == "LEDGER":
                    name = obj.get("NAME") or obj.findtext("NAME.LIST/NAME") or ""
                    parent = obj.findtext("PARENT") or ""
                    if name.lower() in ledger_names:
                        errors.append(f"Ledger '{name}' already exists")
                    elif parent.lower() not in group_names:
                        errors.append(f"Group '{parent}' does not exist!")
                    else:
                        from .models import gst_details

                        gstin, state = gst_details(obj)  # accepts legacy and Prime 3.0+ tags
                        has_new = obj.find("LEDGSTREGDETAILS.LIST") is not None
                        self.data["ledgers"].append({
                            "name": name, "parent": parent,
                            "opening": obj.findtext("OPENINGBALANCE") or "0",
                            "gstin": gstin, "state": state,
                            "gst_format": "prime3" if has_new else "legacy",
                        })
                        ledger_names.add(name.lower())
                        created += 1
                elif tag == "VOUCHER":
                    entries = []
                    total = Decimal("0")
                    bad = None
                    for le in obj.iter("ALLLEDGERENTRIES.LIST"):
                        lname = le.findtext("LEDGERNAME") or ""
                        amt = Decimal(le.findtext("AMOUNT") or "0")
                        if lname.lower() not in ledger_names:
                            bad = f"Ledger '{lname}' does not exist!"
                        total += amt
                        entries.append((lname, amt < 0, f"{abs(amt):.2f}"))
                    if bad:
                        errors.append(bad)
                    elif total != 0:
                        errors.append("Voucher totals do not match!")
                    else:
                        self.data["vouchers"].append({
                            "date": obj.findtext("DATE") or "",
                            "type": obj.findtext("VOUCHERTYPENAME") or obj.get("VCHTYPE", ""),
                            "number": obj.findtext("VOUCHERNUMBER") or "",
                            "party": obj.findtext("PARTYLEDGERNAME") or "",
                            "narration": obj.findtext("NARRATION") or "",
                            "entries": entries,
                        })
                        created += 1
        err_xml = "".join(f"<LINEERROR>{escape(e)}</LINEERROR>" for e in errors)
        return (
            f"<RESPONSE><CREATED>{created}</CREATED><ALTERED>0</ALTERED><DELETED>0</DELETED>"
            f"<LASTVCHID>{len(self.data['vouchers'])}</LASTVCHID><LASTMID>0</LASTMID><COMBINED>0</COMBINED>"
            f"<IGNORED>0</IGNORED><ERRORS>{len(errors)}</ERRORS><CANCELLED>0</CANCELLED>{err_xml}</RESPONSE>"
        )
