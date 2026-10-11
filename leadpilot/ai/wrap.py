"""Untrusted-text handling: strip tag look-alikes, mask phone-like digit runs, wrap."""
from __future__ import annotations

import re

_TAG = re.compile(r"</?\s*lead_message\s*>", re.I)
_PHONEISH = re.compile(r"\+?\d[\d\s\-()]{7,}\d")
_TRANS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def mask_phone_numbers(text: str) -> str:
    def repl(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0).translate(_TRANS))
        return "[number]" if len(digits) >= 10 else m.group(0)

    return _PHONEISH.sub(repl, text)


def clean(text: str) -> str:
    return mask_phone_numbers(_TAG.sub("", text))


def wrap(text: str) -> str:
    return f"<lead_message>\n{clean(text)}\n</lead_message>"
