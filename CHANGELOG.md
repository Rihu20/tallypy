# Changelog

All notable changes to this project are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/).

## [Unreleased]

### Security
- `is_import_request` also returns True when the XML contains `<TALLYMESSAGE` or
  `<IMPORTDATA` anywhere (case-insensitive), so the read-only smoke test refuses
  write payloads even under an "Export" header.

### Added
- Tally Prime 3.0+ GST details: ledger GSTIN/state read from `LEDGSTREGDETAILS.LIST` /
  `LEDMAILINGDETAILS.LIST` with fallback to `PARTYGSTIN` / `LEDSTATENAME`;
  `create_ledger` writes both formats (configurable). `models.gst_details()` helper.
- Mock server returns either format per ledger (`gst_format="mixed"|"legacy"|"prime3"|"both"`)
  and answers version requests.
- `TallyClient.tally_version()` (read-only).
- `scripts/smoke_test.py`: read-only check against a real Tally (version, companies,
  first 20 ledgers, trial-balance totals); refuses every Import request.

## [0.1.0] - 2026-11-27

### Added
- `TallyClient` with company list/select, ledgers, groups, stock items,
  vouchers, day book, trial balance and outstanding bills.
- `create_ledger` and `post_voucher` with local validation.
- Retries with back-off; error classes; XML control-character cleaning.
- `to_dataframe`, `to_records`, `export_excel`.
- `MockTallyServer` for tests and demos.
- Defaults in `data/tally_config.json` (host 127.0.0.1, port 9000, FETCH lists).
