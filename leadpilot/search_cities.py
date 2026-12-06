"""City names and aliases (English, Urdu, short forms) from the packaged city list."""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path


@lru_cache
def _aliases() -> list[tuple[str, str]]:
    path = Path(__file__).parent / "data" / "city_tiers.csv"
    with path.open(encoding="utf-8") as f:
        pairs = [(alias.strip().lower(), row["name"]) for row in csv.DictReader(f)
                 for alias in [row["name"], *(row["aliases"] or "").split("|")] if alias.strip()]
    return sorted(pairs, key=lambda p: -len(p[0]))


def find_city(text: str) -> str | None:
    low = text.lower()
    return next((name for alias, name in _aliases() if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", low)), None)
