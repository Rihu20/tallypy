"""Build Tally XML request envelopes and parse responses."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional, Sequence
from xml.sax.saxutils import escape, quoteattr

from ._config import config
from .errors import TallyImportError, TallyResponseError

# Tally sometimes emits control characters as entities (&#4;) that make XML invalid.
_CHAR_ENTITY = re.compile(r"&#(x[0-9a-fA-F]+|[0-9]+);")
_BAD_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _drop_control_entity(match: "re.Match[str]") -> str:
    ref = match.group(1)
    code = int(ref[1:], 16) if ref[0] in "xX" else int(ref)
    return "" if code < 32 and code not in (9, 10, 13) else match.group(0)


def tally_date(d: date) -> str:
    return d.strftime(config()["xml"]["date_format"])


def _static_vars(company: Optional[str], extra: Optional[Dict[str, str]] = None) -> str:
    parts = [f"<SVEXPORTFORMAT>{config()['xml']['export_format']}</SVEXPORTFORMAT>"]
    if company:
        parts.append(f"<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>")
    for key, val in (extra or {}).items():
        parts.append(f"<{key}>{escape(val)}</{key}>")
    return "<STATICVARIABLES>" + "".join(parts) + "</STATICVARIABLES>"


def collection_request(
    object_type: str,
    company: Optional[str] = None,
    fetch: Optional[Sequence[str]] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    filter_formula: Optional[str] = None,
) -> str:
    """XML that asks Tally for a TDL collection of ``object_type`` (Ledger, Voucher, ...)."""
    fields = list(fetch or config()["fetch"].get(object_type, ["NAME"]))
    extra: Dict[str, str] = {}
    if from_date:
        extra["SVFROMDATE"] = tally_date(from_date)
    if to_date:
        extra["SVTODATE"] = tally_date(to_date)
    coll_name = f"TallyPy{object_type}Collection"
    filt = ""
    systems = ""
    if filter_formula:
        filt = "<FILTERS>TallyPyFilter</FILTERS>"
        systems = f'<SYSTEM TYPE="Formulae" NAME="TallyPyFilter">{escape(filter_formula)}</SYSTEM>'
    return (
        "<ENVELOPE>"
        f"<HEADER><VERSION>{config()['xml']['header_version']}</VERSION>"
        f"<TALLYREQUEST>{config()['xml']['export_request']}</TALLYREQUEST>"
        f"<TYPE>Collection</TYPE><ID>{coll_name}</ID></HEADER>"
        "<BODY><DESC>"
        + _static_vars(company, extra)
        + "<TDL><TDLMESSAGE>"
        f'<COLLECTION NAME="{coll_name}" ISMODIFY="No">'
        f"<TYPE>{escape(object_type)}</TYPE>"
        f"<FETCH>{', '.join(fields)}</FETCH>{filt}"
        "</COLLECTION>" + systems + "</TDLMESSAGE></TDL>"
        "</DESC></BODY></ENVELOPE>"
    )


def version_request() -> str:
    """Read-only export that asks Tally for its version via a computed TDL field."""
    return (
        "<ENVELOPE>"
        f"<HEADER><VERSION>{config()['xml']['header_version']}</VERSION>"
        f"<TALLYREQUEST>{config()['xml']['export_request']}</TALLYREQUEST>"
        "<TYPE>Collection</TYPE><ID>TallyPyVersion</ID></HEADER>"
        "<BODY><DESC>" + _static_vars(None) + "<TDL><TDLMESSAGE>"
        '<COLLECTION NAME="TallyPyVersion" ISMODIFY="No"><TYPE>Company</TYPE><FETCH>NAME</FETCH>'
        f"<COMPUTE>TALLYVERSION:{escape(config()['version_formula'])}</COMPUTE></COLLECTION>"
        "</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
    )


def is_import_request(xml: str) -> bool:
    """``True`` if the envelope would change data in Tally (an Import request)."""
    m = re.search(r"<TALLYREQUEST>\s*([^<]*?)\s*</TALLYREQUEST>", xml, re.IGNORECASE)
    upper = xml.upper()
    # any TALLYMESSAGE / IMPORTDATA block carries data to write, whatever the header says
    return bool(m and "import" in m.group(1).lower()) or "<IMPORTDATA" in upper or "<TALLYMESSAGE" in upper


def import_request(report_name: str, messages: List[str], company: Optional[str]) -> str:
    """Wrap ``TALLYMESSAGE`` bodies in an Import Data envelope."""
    sv = f"<STATICVARIABLES><SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY></STATICVARIABLES>" if company else ""
    body = "".join(f'<TALLYMESSAGE xmlns:UDF="TallyUDF">{m}</TALLYMESSAGE>' for m in messages)
    return (
        "<ENVELOPE><HEADER>"
        f"<TALLYREQUEST>{config()['xml']['import_request']}</TALLYREQUEST></HEADER>"
        "<BODY><IMPORTDATA><REQUESTDESC>"
        f"<REPORTNAME>{escape(report_name)}</REPORTNAME>{sv}"
        f"</REQUESTDESC><REQUESTDATA>{body}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"
    )


def _fmt_amount(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'))}"


def ledger_message(
    name: str,
    parent: str,
    opening_balance: Decimal = Decimal("0"),
    gstin: str = "",
    state: str = "",
    action: str = "Create",
) -> str:
    """``<LEDGER>`` master XML. ``opening_balance`` uses Tally sign (negative = Dr).

    GSTIN/state are written in the formats listed in config ``gst_details.write_formats``:
    ``legacy`` (PARTYGSTIN, LEDSTATENAME) and/or ``prime3`` (LEDGSTREGDETAILS.LIST,
    LEDMAILINGDETAILS.LIST).
    """
    gst_cfg = config()["gst_details"]
    formats = gst_cfg["write_formats"]
    extra = ""
    if "legacy" in formats:
        if gstin:
            extra += f"<PARTYGSTIN>{escape(gstin)}</PARTYGSTIN>"
        if state:
            extra += f"<LEDSTATENAME>{escape(state)}</LEDSTATENAME>"
    if "prime3" in formats:
        if gstin:
            extra += (f"<LEDGSTREGDETAILS.LIST><APPLICABLEFROM>{gst_cfg['applicable_from']}</APPLICABLEFROM>"
                      f"<GSTREGISTRATIONTYPE>Regular</GSTREGISTRATIONTYPE><GSTIN>{escape(gstin)}</GSTIN>"
                      "</LEDGSTREGDETAILS.LIST>")
        if state:
            extra += (f"<LEDMAILINGDETAILS.LIST><APPLICABLEFROM>{gst_cfg['applicable_from']}</APPLICABLEFROM>"
                      f"<STATE>{escape(state)}</STATE></LEDMAILINGDETAILS.LIST>")
    return (
        f"<LEDGER NAME={quoteattr(name)} ACTION={quoteattr(action)}>"
        f"<NAME.LIST><NAME>{escape(name)}</NAME></NAME.LIST>"
        f"<PARENT>{escape(parent)}</PARENT>"
        f"<OPENINGBALANCE>{_fmt_amount(opening_balance)}</OPENINGBALANCE>{extra}"
        "</LEDGER>"
    )


def voucher_message(voucher: "object") -> str:
    """``<VOUCHER>`` XML for a :class:`tallypy.models.Voucher`."""
    from .models import Voucher

    assert isinstance(voucher, Voucher)
    neg_debit = config()["xml"]["debit_is_negative"]
    lines = []
    for e in voucher.entries:
        # Tally XML: debit amounts are negative (configurable via debit_is_negative)
        amt = -e.amount if e.is_debit == neg_debit else e.amount
        lines.append(
            "<ALLLEDGERENTRIES.LIST>"
            f"<LEDGERNAME>{escape(e.ledger)}</LEDGERNAME>"
            f"<ISDEEMEDPOSITIVE>{'Yes' if e.is_debit else 'No'}</ISDEEMEDPOSITIVE>"
            f"<AMOUNT>{_fmt_amount(amt)}</AMOUNT>"
            "</ALLLEDGERENTRIES.LIST>"
        )
    vt = voucher.voucher_type
    party = f"<PARTYLEDGERNAME>{escape(voucher.party)}</PARTYLEDGERNAME>" if voucher.party else ""
    num = f"<VOUCHERNUMBER>{escape(voucher.number)}</VOUCHERNUMBER>" if voucher.number else ""
    narr = f"<NARRATION>{escape(voucher.narration)}</NARRATION>" if voucher.narration else ""
    assert voucher.date is not None
    return (
        f"<VOUCHER VCHTYPE={quoteattr(vt)} ACTION=\"Create\">"
        f"<DATE>{tally_date(voucher.date)}</DATE>"
        f"<VOUCHERTYPENAME>{escape(vt)}</VOUCHERTYPENAME>{num}{party}{narr}"
        + "".join(lines)
        + "</VOUCHER>"
    )


# --------------------------------------------------------------- responses
def clean_xml(raw: str) -> str:
    """Remove control characters/entities Tally sometimes includes."""
    return _BAD_CHARS.sub("", _CHAR_ENTITY.sub(_drop_control_entity, raw))


def parse_response(raw: str) -> ET.Element:
    """Parse Tally's reply and raise :class:`TallyResponseError` on error replies."""
    text = clean_xml(raw).strip()
    if not text:
        raise TallyResponseError("Empty response from Tally", raw=raw)
    if text.lower().startswith("unknown request"):
        raise TallyResponseError("Tally: Unknown Request, cannot be processed", raw=raw)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise TallyResponseError(f"Could not parse Tally XML: {exc}", raw=raw) from exc
    if (root.text or "").strip().lower().startswith("unknown request"):
        raise TallyResponseError("Tally: Unknown Request, cannot be processed", raw=raw)
    errors = [(e.text or "").strip() for e in root.iter("LINEERROR") if (e.text or "").strip()]
    status = root.find("HEADER/STATUS")
    if status is not None and (status.text or "").strip() == "0":
        errors = errors or ["Tally returned STATUS 0"]
    if errors and root.find(".//CREATED") is None:
        raise TallyResponseError("; ".join(errors), errors=errors, raw=raw)
    return root


def parse_import_result(root: ET.Element, raw: str = "") -> Dict[str, int]:
    """Read CREATED/ALTERED/ERRORS counters and raise if Tally reported errors."""
    counters = {}
    for key in ("CREATED", "ALTERED", "DELETED", "IGNORED", "ERRORS", "CANCELLED", "EXCEPTIONS"):
        node = root.find(f".//{key}")
        counters[key.lower()] = int((node.text or "0").strip() or 0) if node is not None else 0
    line_errors = [(e.text or "").strip() for e in root.iter("LINEERROR") if (e.text or "").strip()]
    if counters["errors"] or counters["exceptions"] or line_errors:
        msg = "; ".join(line_errors) or f"Tally reported {counters['errors']} error(s)"
        raise TallyImportError(msg, errors=line_errors, raw=raw)
    return counters
