"""Grammar inventory readers (ADR-019): item reference -> framework level, nothing else.

Only the item number and its level are read; the inventory's own descriptions are not
imported, because DeepLingo writes its explanations and examples itself.
"""
from __future__ import annotations

import csv

HSK_BAND_7_9 = "HSK7"  # GF 0025-2021 lists levels 7-9 as one band


def load_gf0025_grammar(path: str) -> dict[str, str]:
    """HSK 3.0 grammar syllabus (GF 0025-2021) as extracted by ivankra/hsk30 (`No`, `Level`)."""
    with open(path, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows or not {"No", "Level"} <= set(rows[0]):
        raise ValueError("expected a GF 0025-2021 grammar CSV with No and Level columns")
    return {row["No"].strip(): hsk_level(row["Level"]) for row in rows if row["No"].strip()}


def hsk_level(value: str) -> str:
    value = value.strip()
    if value == "7-9":
        return HSK_BAND_7_9
    if value.isdigit() and 1 <= int(value) <= 6:
        return f"HSK{value}"
    raise ValueError(f"unknown HSK level {value!r}")
