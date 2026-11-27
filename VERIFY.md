# Items to verify against real Tally Prime

All tests run against the bundled mock server, which was built from Tally's
published XML-interface documentation. Please confirm these against a real
Tally Prime (4.x / 5.x) and Tally.ERP 9 instance.

| # | Item | Where | Why unsure |
|---|------|-------|-----------|
| 1 | Debit amounts/balances are **negative** in XML exports and imports | `data/tally_config.json` → `debit_is_negative`; `models.parse_amount` | Widely documented, but confirm for ledgers, bills **and** stock values (stock `OPENINGVALUE` sign) |
| 2 | Collection type names `Company`, `Ledger`, `Group`, `StockItem`, `Voucher`, `Bill` and their FETCH fields | `data/tally_config.json` → `fetch` | `Bill` collection and field names `BILLDATE`, `BILLDUEDATE`, `CLOSINGBALANCE` are the least certain; may need a `Ledger` collection with `BILLALLOCATIONS` instead |
| 3 | `SVFROMDATE`/`SVTODATE` change `CLOSINGBALANCE` in a Ledger collection | `client.trial_balance` | Closing balance may need `$ClosingBalance` via a COMPUTE field |
| 4 | Error texts: "Could not set 'SVCurrentCompany'…", "Voucher totals do not match!", "Ledger 'X' does not exist!", duplicate ledger message | `mock.py` | Mock wording is approximate; client only relies on the `LINEERROR` tag and `ERRORS` counter |
| 5 | `TALLYREQUEST` values `Export` / `Import Data` and `REPORTNAME` `All Masters` / `Vouchers` | `xmlreq.py`, config | Tally Prime accepts both old (`Export Data`) and new forms; confirm |
| 6 | Response encoding (UTF-8 vs UTF-16) | `client._decode` | Tally can reply in UTF-16 depending on settings; both are handled |
| 7 | Default host `127.0.0.1` | config | Chosen to avoid the Windows IPv6 `localhost` delay; confirm Tally doesn't bind only to a LAN IP |
| 8 | Ledger GST details: Prime 3.0+ `LEDGSTREGDETAILS.LIST/GSTIN` (latest `APPLICABLEFROM`) and `LEDMAILINGDETAILS.LIST/STATE`; fallback `PARTYGSTIN` / `LEDSTATENAME` | `models.gst_details`, config `fetch.Ledger`, `gst_details` | Tag names inside the blocks (`GSTIN`, `STATE`, `PLACEOFSUPPLY`, `GSTREGISTRATIONTYPE`) come from documentation, not a real export. Run `scripts/smoke_test.py` and compare with an XML export of a ledger |
| 8a | Importing a ledger with **both** legacy and Prime 3.0 GST tags is accepted by every release | `gst_details.write_formats` | If an old release rejects the new block (or vice versa), drop one format in config |
| 8c | Read requests never contain `TALLYMESSAGE` (they use `TDLMESSAGE`), so the hardened read-only guard doesn't block them | `xmlreq.is_import_request` | Confirmed for tallypy's own requests by tests; check any custom TDL you add | - |
| 8b | Tally version via TDL formula `$$SysInfo:Version` in a computed collection field | config `version_formula`, `TallyClient.tally_version` | Formula name unconfirmed; the smoke test prints `unknown` if Tally doesn't answer |
