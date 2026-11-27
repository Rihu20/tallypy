# tallypy

> A friendly Python SDK for **Tally Prime's XML/HTTP interface** (port 9000): read ledgers, groups, stock items, vouchers, trial balance, day book and outstanding bills as Python objects or pandas DataFrames, and create ledgers and post vouchers with validation. It ships with a mock Tally server, so you can develop without Tally installed.

[![CI](https://github.com/Rihu20/tallypy/actions/workflows/ci.yml/badge.svg)](https://github.com/Rihu20/tallypy/actions)
![Python](https://img.shields.io/badge/python-3.9%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

- Zero required dependencies (stdlib `urllib` + `xml.etree`)
- Typed dataclasses: `Company`, `Ledger`, `Group`, `StockItem`, `Voucher`, `Bill`, `TrialBalanceRow`
- `to_dataframe()` (pandas) and `export_excel()` (openpyxl) as optional extras
- Retries with exponential back-off, clear error classes, cleans Tally's invalid XML characters
- Local validation before posting (Dr = Cr, ledgers exist, parent group exists, GSTIN shape)
- `tallypy.mock.MockTallyServer`: an in-memory fake Tally for tests and demos

## Install

```bash
pip install tallypy              # core
pip install "tallypy[all]"       # + pandas and openpyxl
```

**Enable Tally's HTTP server:** in Tally Prime press *F1 (Help) > Settings >
Connectivity > Client/Server configuration*, set *TallyPrime acts as* = **Both**
and *Port* = **9000**, then restart Tally and open (load) your company.

## Usage

### 1. Connect and choose a company

```python
from tallypy import TallyClient

tally = TallyClient()                    # 127.0.0.1:9000
print([c.name for c in tally.list_companies()])
tally.select_company("Demo Traders Pvt Ltd")
```

### 2. Ledgers and groups (with balances)

```python
for led in tally.ledgers(parent="Sundry Debtors"):
    print(led.name, led.gstin, abs(led.closing_balance), led.closing_dr_cr)
groups = tally.groups()
stock = tally.stock_items()
```

### 3. Vouchers, day book, trial balance

```python
from datetime import date
from tallypy import trial_balance_totals

sales = tally.vouchers(date(2025, 4, 1), date(2025, 4, 30), voucher_type="Sales")
today = tally.day_book(date(2025, 4, 20))
tb = tally.trial_balance(to_date=date(2026, 3, 31))
print(trial_balance_totals(tb))   # {'debit': ..., 'credit': ..., 'difference': Decimal('0')}
```

### 4. Outstanding bills and ageing

```python
for bill in tally.outstanding_bills(receivable=True):
    print(bill.party, bill.name, abs(bill.amount), bill.overdue_days())
```

### 5. pandas and Excel

```python
from tallypy import to_dataframe, export_excel

df = to_dataframe(tally.ledgers())
export_excel("tally_dump.xlsx", {
    "Ledgers": tally.ledgers(),
    "Vouchers": tally.vouchers(),          # one row per ledger entry
    "Trial Balance": tally.trial_balance(),
})
```

### 6. Create a ledger and post a voucher

```python
from tallypy import make_voucher

tally.create_ledger("New Customer", "Sundry Debtors", gstin="27AAPFU0939F1ZV", state="Maharashtra")

v = make_voucher("Sales", date(2025, 4, 25),
                 debits={"New Customer": 1180},
                 credits={"Sales": 1000, "Output CGST": 90, "Output SGST": 90},
                 number="INV-002", party="New Customer")
tally.post_voucher(v)        # raises TallyValidationError if Dr != Cr or a ledger is missing
```

### 7. Develop and test without Tally

```python
from tallypy.mock import MockTallyServer

with MockTallyServer() as fake:
    t = TallyClient(port=fake.port, company="Demo Traders Pvt Ltd")
    print(t.trial_balance())
```

### 8. Read-only smoke test against your real Tally

```bash
python scripts/smoke_test.py                          # 127.0.0.1:9000, first loaded company
python scripts/smoke_test.py --port 9000 --company "My Company Pvt Ltd"
```

It prints the Tally version, the loaded companies, the first 20 ledgers (with
GSTIN) and the trial-balance totals. It **never writes**: every request goes
through a client that refuses any Import request, and `create_ledger` /
`post_voucher` are disabled. Please share the output (without confidential
names) in an issue when you test a new Tally release.

## GST details: Tally Prime 3.0+ and older

Ledger GSTIN and state are read from `LEDGSTREGDETAILS.LIST` (latest
`APPLICABLEFROM`) and `LEDMAILINGDETAILS.LIST` (Tally Prime 3.0+), falling back to
`PARTYGSTIN` / `LEDSTATENAME` on older releases. `create_ledger` writes both
formats (configurable in `data/tally_config.json` → `gst_details.write_formats`).

## Errors

| Exception | When |
|-----------|------|
| `TallyConnectionError` | Tally not running / wrong port (after retries) |
| `TallyResponseError` | Tally replied with `LINEERROR`, "Unknown Request", or bad XML |
| `TallyImportError` | Create/alter was rejected (`ERRORS > 0`) |
| `TallyValidationError` | Local checks failed before sending |

## Sign convention

Tally's XML uses **negative = Debit** for balances and voucher amounts. Models
keep that sign (`Ledger.closing_balance`, `Bill.amount`); `VoucherEntry` uses a
positive `amount` with `is_debit` to avoid confusion. The convention is set in
`data/tally_config.json` (`debit_is_negative`).

## हिंदी सारांश

`tallypy` Tally Prime से Python में जुड़ने की लाइब्रेरी है (XML/HTTP, पोर्ट 9000)।
इससे लेजर, ग्रुप, स्टॉक आइटम, वाउचर, ट्रायल बैलेंस, डे बुक और बकाया बिल पढ़ सकते हैं,
pandas DataFrame या Excel में निकाल सकते हैं, और नए लेजर बना कर वाउचर पोस्ट कर सकते हैं
(Dr = Cr की जाँच के साथ)। टेस्ट के लिए नकली (mock) Tally सर्वर भी साथ आता है।

## Contributing

Real-Tally testers are especially welcome — the mock is based on documented
behaviour and needs confirming against Tally Prime 4.x/5.x. See
[CONTRIBUTING.md](CONTRIBUTING.md), [GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md)
and [VERIFY.md](VERIFY.md). Never commit real company data.

## License

MIT © Himanshu Dhyani. Tally and Tally Prime are trademarks of Tally
Solutions Pvt. Ltd.; this project is not affiliated with them.
