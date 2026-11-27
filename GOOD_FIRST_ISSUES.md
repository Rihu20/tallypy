# Good First Issues

1. **Inventory entries in vouchers** — support `ALLINVENTORYENTRIES.LIST`
   (stock item, quantity, rate, amount) when parsing and posting sales/purchase
   vouchers. Extend the mock server too.

2. **Alter / delete ledger** — `alter_ledger(name, **changes)` and
   `delete_ledger(name)` using `ACTION="Alter"` / `"Delete"`. Add mock support.

3. **CLI** — `tallypy ledgers --company X --excel out.xlsx`,
   `tallypy tb --to 2026-03-31`. Use argparse, add tests with the mock server.

4. **Cost centres and voucher types** — add `CostCentre` and `VoucherType`
   models and `cost_centres()` / `voucher_types()` methods.

5. **Ageing buckets** — `ageing(bills, as_of, buckets=(30, 60, 90))` returning a
   party-wise table (0–30, 31–60, 61–90, 90+ days).
