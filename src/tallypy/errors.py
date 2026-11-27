"""Exceptions raised by tallypy."""

from __future__ import annotations

from typing import List, Optional


class TallyError(Exception):
    """Base class for all tallypy errors."""


class TallyConnectionError(TallyError):
    """Tally is not reachable (not running, wrong port, ODBC/HTTP server disabled)."""


class TallyResponseError(TallyError):
    """Tally answered, but with an error (LINEERROR, unknown request, bad XML)."""

    def __init__(self, message: str, errors: Optional[List[str]] = None, raw: str = "") -> None:
        super().__init__(message)
        self.errors = errors or []
        self.raw = raw


class TallyImportError(TallyResponseError):
    """An import (create ledger / post voucher) was rejected by Tally."""


class TallyValidationError(TallyError, ValueError):
    """Data failed local validation before being sent to Tally."""
