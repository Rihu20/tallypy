"""READ-ONLY smoke test against a real Tally Prime.

Prints the Tally version, the loaded companies, the first 20 ledgers and the
trial-balance totals. It NEVER sends an Import request: every request passes
through ``ReadOnlyTallyClient.post``, which refuses anything that would change data.

Usage (Tally running with the HTTP server on, a company loaded):

    python scripts/smoke_test.py
    python scripts/smoke_test.py --host 127.0.0.1 --port 9000 --company "My Company Pvt Ltd"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tallypy import TallyClient, TallyError, trial_balance_totals  # noqa: E402
from tallypy.xmlreq import is_import_request  # noqa: E402


class ReadOnlyViolation(RuntimeError):
    """Raised if anything tries to send an Import (write) request."""


class ReadOnlyTallyClient(TallyClient):
    """A TallyClient that can only read."""

    def post(self, xml: str) -> str:  # type: ignore[override]
        if is_import_request(xml):
            raise ReadOnlyViolation("smoke_test.py is read-only: refusing to send an Import request")
        return super().post(xml)

    def create_ledger(self, *a, **k):  # type: ignore[no-untyped-def]
        raise ReadOnlyViolation("smoke_test.py is read-only")

    def post_voucher(self, *a, **k):  # type: ignore[no-untyped-def]
        raise ReadOnlyViolation("smoke_test.py is read-only")


def run(host: str = "127.0.0.1", port: int = 9000, company: Optional[str] = None, retries: int = 1) -> int:
    tally = ReadOnlyTallyClient(host=host, port=port, retries=retries)
    print(f"Connecting to Tally at {tally.url} (read-only) ...")
    try:
        print(f"Tally version: {tally.tally_version()}")
        companies = tally.list_companies()
        print(f"Companies loaded: {len(companies)}")
        for c in companies:
            print(f"  - {c.name} (books from {c.books_from})")
        if not companies:
            print("No company is loaded in Tally - open one and re-run.")
            return 1
        chosen = tally.select_company(company) if company else tally.select_company(companies[0].name)
        print(f"\nUsing company: {chosen.name}")
        ledgers = tally.ledgers()
        print(f"Ledgers: {len(ledgers)} (first 20)")
        for led in ledgers[:20]:
            gst = f"  GSTIN {led.gstin}" if led.gstin else ""
            print(f"  {led.name:<40} {led.parent:<25} {abs(led.closing_balance):>15} {led.closing_dr_cr}{gst}")
        totals = trial_balance_totals(tally.trial_balance())
        print(f"\nTrial balance: Dr {totals['debit']}  Cr {totals['credit']}  difference {totals['difference']}")
        if totals["difference"] != 0:
            print("NOTE: trial balance does not tally - check sign convention in VERIFY.md")
    except TallyError as exc:
        print(f"FAILED: {exc}")
        return 1
    print("\nSmoke test finished. Nothing was written to Tally.")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=9000)
    p.add_argument("--company", help="Company name (default: first loaded company)")
    a = p.parse_args(argv)
    return run(a.host, a.port, a.company)


if __name__ == "__main__":
    sys.exit(main())
