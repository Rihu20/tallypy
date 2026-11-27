"""tallypy: Python SDK for the Tally Prime XML/HTTP interface."""

__version__ = "0.1.0"

from .client import TallyClient, make_voucher, trial_balance_totals
from .errors import (
    TallyConnectionError,
    TallyError,
    TallyImportError,
    TallyResponseError,
    TallyValidationError,
)
from .export import export_excel, to_dataframe, to_records
from .models import (
    Bill,
    Company,
    Group,
    Ledger,
    StockItem,
    TrialBalanceRow,
    Voucher,
    VoucherEntry,
    parse_amount,
    parse_date,
    parse_quantity,
)

__all__ = [
    "__version__",
    "TallyClient",
    "make_voucher",
    "trial_balance_totals",
    "TallyError",
    "TallyConnectionError",
    "TallyResponseError",
    "TallyImportError",
    "TallyValidationError",
    "export_excel",
    "to_dataframe",
    "to_records",
    "Bill",
    "Company",
    "Group",
    "Ledger",
    "StockItem",
    "TrialBalanceRow",
    "Voucher",
    "VoucherEntry",
    "parse_amount",
    "parse_date",
    "parse_quantity",
]
