"""Convert tallypy objects to pandas DataFrames and Excel workbooks."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Union


def to_records(items: Iterable[Any]) -> List[Dict[str, Any]]:
    """Dataclass objects -> list of flat dicts.

    Vouchers are flattened to one row per ledger entry so they fit a table.
    """
    rows: List[Dict[str, Any]] = []
    for item in items:
        data = asdict(item) if is_dataclass(item) else dict(item)
        entries = data.pop("entries", None)
        if entries is None:
            rows.append(data)
            continue
        for e in entries or [{}]:
            row = dict(data)
            row["ledger"] = e.get("ledger")
            row["debit"] = e.get("amount") if e.get("is_debit") else None
            row["credit"] = e.get("amount") if e and not e.get("is_debit") else None
            rows.append(row)
    return rows


def to_dataframe(items: Iterable[Any]) -> "Any":
    """Return a ``pandas.DataFrame``. Decimals become floats.

    Requires ``pip install tallypy[pandas]``.
    """
    try:
        import pandas as pd
    except ImportError as exc:  # pragma: no cover
        raise ImportError("to_dataframe needs pandas: pip install 'tallypy[pandas]'") from exc
    records = [{k: float(v) if isinstance(v, Decimal) else v for k, v in r.items()} for r in to_records(items)]
    return pd.DataFrame.from_records(records)


def _cell(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (str, int, float, date)) or value is None:
        return value
    return str(value)


def export_excel(path: Union[str, Path], sheets: Dict[str, Sequence[Any]]) -> Path:
    """Write ``{"Ledgers": [...], "Vouchers": [...]}`` to an ``.xlsx`` file (needs openpyxl)."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError as exc:  # pragma: no cover
        raise ImportError("export_excel needs openpyxl: pip install 'tallypy[excel]'") from exc
    wb = Workbook()
    wb.remove(wb.active)
    for title, items in sheets.items():
        ws = wb.create_sheet(title[:31])
        records = to_records(items)
        if not records:
            ws.append(["(no data)"])
            continue
        headers = list(records[0].keys())
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in records:
            ws.append([_cell(r.get(h)) for h in headers])
        for col, h in enumerate(headers, start=1):
            ws.column_dimensions[ws.cell(1, col).column_letter].width = max(12, len(h) + 2)
    out = Path(path)
    wb.save(out)
    return out
