import importlib.util
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from tallypy import TallyClient
from tallypy.mock import DEMO_COMPANY, MockTallyServer
from tallypy.models import Ledger, gst_details
from tallypy.xmlreq import import_request, is_import_request, ledger_message, version_request

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "smoke_test.py"


def load_script():
    spec = importlib.util.spec_from_file_location("smoke_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------- GST details parsing
def test_mixed_formats_from_mock(tally):
    by = {l.name: l for l in tally.ledgers()}
    assert by["ABC Retail"].gstin == "27AAPFU0939F1ZV" and by["ABC Retail"].state == "Maharashtra"  # legacy
    assert by["XYZ Suppliers"].gstin == "29AAPFU0939F1ZR" and by["XYZ Suppliers"].state == "Karnataka"  # prime3


@pytest.mark.parametrize("fmt", ["legacy", "prime3", "both"])
def test_each_server_format(fmt):
    with MockTallyServer(gst_format=fmt) as srv:
        t = TallyClient(port=srv.port, company=DEMO_COMPANY, retries=0)
        led = next(l for l in t.ledgers() if l.name == "XYZ Suppliers")
        assert (led.gstin, led.state) == ("29AAPFU0939F1ZR", "Karnataka")
        raw = srv.requests[-1]
        assert "LEDGSTREGDETAILS.LIST" in raw  # we FETCH the Prime 3.0 block


def test_bad_mock_format():
    with pytest.raises(ValueError):
        MockTallyServer(gst_format="weird")


def test_new_tags_win_and_latest_block_used():
    e = ET.fromstring(
        "<LEDGER NAME='X'><PARTYGSTIN>OLDGSTIN</PARTYGSTIN><LEDSTATENAME>Goa</LEDSTATENAME>"
        "<LEDGSTREGDETAILS.LIST><APPLICABLEFROM>20230401</APPLICABLEFROM><GSTIN>27aapfu0939f1zv</GSTIN></LEDGSTREGDETAILS.LIST>"
        "<LEDGSTREGDETAILS.LIST><APPLICABLEFROM>20170701</APPLICABLEFROM><GSTIN>EARLIER</GSTIN></LEDGSTREGDETAILS.LIST>"
        "<LEDMAILINGDETAILS.LIST><STATE>Maharashtra</STATE></LEDMAILINGDETAILS.LIST></LEDGER>"
    )
    assert gst_details(e) == ("27AAPFU0939F1ZV", "Maharashtra")


def test_fallbacks():
    legacy = ET.fromstring("<LEDGER><PARTYGSTIN>29AAPFU0939F1ZR</PARTYGSTIN><LEDSTATENAME>Karnataka</LEDSTATENAME></LEDGER>")
    assert gst_details(legacy) == ("29AAPFU0939F1ZR", "Karnataka")
    pos_only = ET.fromstring("<LEDGER><LEDGSTREGDETAILS.LIST><GSTIN>X</GSTIN><PLACEOFSUPPLY>Kerala</PLACEOFSUPPLY>"
                             "</LEDGSTREGDETAILS.LIST></LEDGER>")
    assert gst_details(pos_only) == ("X", "Kerala")
    assert gst_details(ET.fromstring("<LEDGER/>")) == ("", "")
    assert Ledger.from_xml(legacy).gstin == "29AAPFU0939F1ZR"


def test_create_ledger_writes_both_formats(tally, server):
    tally.create_ledger("Prime Customer", "Sundry Debtors", gstin="27AAPFU0939F1ZV", state="Maharashtra")
    sent = server.requests[-1]
    assert "<PARTYGSTIN>27AAPFU0939F1ZV</PARTYGSTIN>" in sent
    assert "<LEDGSTREGDETAILS.LIST>" in sent and "<GSTIN>27AAPFU0939F1ZV</GSTIN>" in sent
    assert "<LEDMAILINGDETAILS.LIST>" in sent and "<STATE>Maharashtra</STATE>" in sent
    led = next(l for l in tally.ledgers() if l.name == "Prime Customer")
    assert led.gstin == "27AAPFU0939F1ZV" and led.state == "Maharashtra"


def test_write_formats_configurable(monkeypatch):
    from tallypy import xmlreq

    cfg = dict(xmlreq.config())
    cfg["gst_details"] = {**cfg["gst_details"], "write_formats": ["prime3"]}
    monkeypatch.setattr(xmlreq, "config", lambda: cfg)
    xml = ledger_message("A", "Sundry Debtors", gstin="27AAPFU0939F1ZV")
    assert "PARTYGSTIN" not in xml and "LEDGSTREGDETAILS.LIST" in xml


# ------------------------------------------------------------- version + guard
def test_tally_version(tally):
    assert tally.tally_version() == "TallyPrime Mock 5.0"


def test_tally_version_unknown(tally, server):
    server.raw_response = "<ENVELOPE><BODY><DATA><LINEERROR>No company</LINEERROR></DATA></BODY></ENVELOPE>"
    assert tally.tally_version() == "unknown"


def test_is_import_request():
    assert is_import_request(import_request("Vouchers", ["<VOUCHER/>"], None))
    assert not is_import_request(version_request())
    assert is_import_request("<ENVELOPE><HEADER><TALLYREQUEST> import </TALLYREQUEST></HEADER></ENVELOPE>")


@pytest.mark.parametrize("xml", [
    "<ENVELOPE><HEADER><TALLYREQUEST>Export</TALLYREQUEST></HEADER><BODY><TALLYMESSAGE><LEDGER/></TALLYMESSAGE></BODY></ENVELOPE>",
    "<ENVELOPE><BODY><importdata><REQUESTDATA/></importdata></BODY></ENVELOPE>",
    '<ENVELOPE><tallymessage xmlns:UDF="TallyUDF"><VOUCHER/></tallymessage></ENVELOPE>',
])
def test_is_import_request_catches_hidden_write_blocks(xml):
    assert is_import_request(xml)


def test_read_requests_are_not_flagged():
    from tallypy.xmlreq import collection_request

    assert not is_import_request(collection_request("Ledger", company="X"))  # uses TDLMESSAGE, not TALLYMESSAGE


def test_smoke_client_refuses_disguised_import():
    mod = load_script()
    t = mod.ReadOnlyTallyClient(port=1, retries=0)
    with pytest.raises(mod.ReadOnlyViolation):
        t.post("<ENVELOPE><HEADER><TALLYREQUEST>Export</TALLYREQUEST></HEADER>"
               "<BODY><TALLYMESSAGE><LEDGER NAME='X'/></TALLYMESSAGE></BODY></ENVELOPE>")


# ------------------------------------------------------------------ smoke test
def test_smoke_script_against_mock_is_read_only(capsys):
    mod = load_script()
    with MockTallyServer() as srv:
        assert mod.run(port=srv.port, retries=0) == 0
        assert srv.requests and not any(is_import_request(r) for r in srv.requests)
    out = capsys.readouterr().out
    assert "TallyPrime Mock 5.0" in out and DEMO_COMPANY in out
    assert "difference 0" in out and "Nothing was written" in out


def test_smoke_client_refuses_writes():
    mod = load_script()
    t = mod.ReadOnlyTallyClient(port=1, retries=0)
    with pytest.raises(mod.ReadOnlyViolation):
        t.post(import_request("All Masters", [ledger_message("A", "B")], None))
    with pytest.raises(mod.ReadOnlyViolation):
        t.create_ledger("A", "B")
    with pytest.raises(mod.ReadOnlyViolation):
        t.post_voucher(None)


def test_smoke_script_reports_connection_failure(capsys):
    mod = load_script()
    assert mod.run(port=1, retries=0) == 1
    assert "FAILED" in capsys.readouterr().out


def test_smoke_script_never_imports_source():
    import re

    text = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"(?<!\w)import_request\(", text)  # is_import_request( is fine
    assert "voucher_message" not in text and "ledger_message" not in text
