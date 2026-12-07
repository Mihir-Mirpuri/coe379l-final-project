"""Text helpers shared by the pre-gate checks and the regex baseline."""
from __future__ import annotations

import math
import re
from typing import Optional

_LOAD_RE = re.compile(r"\bLD[\s#\-]*?(\d{4})\b", re.IGNORECASE)
_MONEY_RE = re.compile(r"\$?\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?\b", re.IGNORECASE)
# Numbers that are IDs, not money: load IDs, MC and DOT numbers.
_ID_RE = re.compile(r"\bLD[\s#\-]*?\d{4}\b|\b(?:MC|DOT)\s*(?:#|no\.?|number)?\s*[:#]?\s*\d[\d\- ]*\d", re.IGNORECASE)
_PER_MILE_RE = re.compile(
    r"\$?\s*(\d+(?:\.\d+)?)\s*(?:/|per\s*)\s*mi(?:le)?\b.*?(\d{1,3}(?:,\d{3})+|\d+)\s*mi(?:les)?\b",
    re.IGNORECASE | re.DOTALL,
)


def collapse(text: str) -> str:
    """Lower-case and squeeze whitespace, for substring comparisons."""
    return re.sub(r"\s+", " ", text or "").strip().lower()


def normalize_mc(value: Optional[str]) -> Optional[str]:
    """'MC#774-502' -> '774502'. Returns None unless 1 to 8 digits remain."""
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    return digits if 1 <= len(digits) <= 8 else None


def normalize_load_id(value: Optional[str]) -> Optional[str]:
    """'ld8848', 'LD 8848', 'LD-8848' -> 'LD-8848'."""
    if value is None:
        return None
    m = _LOAD_RE.search(str(value))
    return f"LD-{m.group(1)}" if m else None


def load_ids_in(text: str) -> list[str]:
    """Every distinct load ID mentioned, in order."""
    seen: list[str] = []
    for m in _LOAD_RE.finditer(text or ""):
        lid = f"LD-{m.group(1)}"
        if lid not in seen:
            seen.append(lid)
    return seen


def parse_amount(text: Optional[str]) -> Optional[float]:
    """Dollar amount in a short phrase: '$2,150', '2.7k', '1250', '$1.85/mi x 1,050 mi' -> 1942.5."""
    if not text:
        return None
    text = _ID_RE.sub(" ", text)
    per_mile = _PER_MILE_RE.search(text)
    if per_mile:
        rate, miles = float(per_mile.group(1)), float(per_mile.group(2).replace(",", ""))
        return round(rate * miles, 2)
    m = _MONEY_RE.search(text)
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    if m.group(2):
        value *= 1000
    return value


def positive_amount(value) -> Optional[float]:
    """The value as a float if it is a finite number above zero, else None. True is not a number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value > 0 else None


def amounts_close(a: Optional[float], b: Optional[float], tolerance: float = 1.0) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tolerance
