"""Text normalisation shared by the extractor ensemble.

Goals:
- Make ALL-CAPS, Arabic/Persian digits, zero-width characters and repeated
  letters behave the same as their plain equivalents.
- Never destroy the original text: callers keep the raw message for display
  and only pass the normalised copy to feature extraction.
"""
from __future__ import annotations

import re
import unicodedata

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\ufeff"), None)
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
# Only collapse repeated *letters*: "urgenttt" -> "urgentt". Never touch digits
# ("45,000" must not become "45,00").
_REPEAT = re.compile(r"([A-Za-z])\1{2,}", re.UNICODE)
_SPACE = re.compile(r"\s+")
_URDU_STOP = str.maketrans({"۔": ".", "،": ",", "؛": ";", "؟": "?"})


def normalize_text(text: str) -> str:
    """Return a normalised copy suitable for matching and model features."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = t.translate(_ZERO_WIDTH).translate(_DIGITS).translate(_URDU_STOP)
    t = _REPEAT.sub(r"\1\1", t)
    t = _SPACE.sub(" ", t).strip()
    return t


def model_text(text: str) -> str:
    """Lower-cased normal form. Case must not change predictions."""
    return normalize_text(text).lower()
