"""Load ``data/tally_config.json``."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from typing import Any, Dict


@lru_cache(maxsize=None)
def config() -> Dict[str, Any]:
    """Return the bundled Tally defaults (connection, XML, FETCH lists)."""
    text = resources.files("tallypy").joinpath("data").joinpath("tally_config.json").read_text(encoding="utf-8")
    return json.loads(text)
