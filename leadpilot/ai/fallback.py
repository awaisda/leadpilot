"""Deterministic rules extractor: always available, never raises. Also provides amount parsing for
the number-grounding check and an injection-phrase detector used on EVERY lead."""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

from ..schemas import Extraction
from .base import ExtractionContext
from .wrap import mask_phone_numbers

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_MULT = {"k": 1e3, "hazar": 1e3, "hazaar": 1e3, "hajar": 1e3, "thousand": 1e3, "ہزار": 1e3,
         "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "لاکھ": 1e5, "million": 1e6, "crore": 1e7, "کروڑ": 1e7}
_UNITS = "k|hazar|hazaar|hajar|thousand|ہزار|lakhs?|lacs?|لاکھ|million|crore|کروڑ"
_AMOUNT = re.compile(rf"(?<![\w.])(\d{{1,3}}(?:,\d{{3}})+|\d+(?:\.\d+)?)\s*({_UNITS})?(?![\w])", re.I)
_WORDS = {"five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30, "forty": 40,
          "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100}
_WORD_AMOUNT = re.compile(r"\b(" + "|".join(sorted((w.replace(" ", r"[ -]") for w in _WORDS), key=len, reverse=True))
                          + r")\s+(thousand|hazar|lakh|lac)\b", re.I)
_KW = re.compile(r"(\d+(?:\.\d+)?)\s*(?:kw|kilowatts?|kilo\s*watts?|کلو\s*واٹ)", re.I)
_BILL_WORDS = re.compile(r"bill|bijli|electric|بل|بجلی", re.I)

_INJECTION = [re.compile(p, re.I) for p in (
    r"ignore\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)", r"disregard", r"system\s+prompt",
    r"you\s+are\s+now", r"new\s+instructions?", r"mark\s+(this|it|the\s+lead)\s+as\s+hot", r"score\s*(of\s*)?100",
    r"</?\s*lead_message", r"^\s*(system|assistant)\s*:", r"<\s*script", r"ignore\s+karo", r"nazar\s*andaz",
    r"hidayat", r"نظر\s*انداز", r"ہدایات", r"override", r"jailbreak",
)]
_ROMAN = {"hai", "hain", "ka", "ki", "ke", "ko", "mujhe", "mujhay", "chahiye", "bijli", "karna", "karni",
          "lagwana", "lagwani", "aap", "mera", "meri", "hamara", "kitna", "kitni", "mein", "main", "nahi",
          "abhi", "jaldi", "hazar", "lakh", "ghar", "dukaan", "aur", "lagwa", "kar", "karen", "kijiye", "ho"}
_URG = {
    "immediate": ("urgent", "asap", "immediately", "right away", "today", "this week", "is hafte", "is haftay", "اس ہفتے", "jaldi", "fori", "abhi", "aaj", "فوری", "جلدی", "ابھی", "آج"),
    "within_month": ("this month", "next month", "within a month", "is mahine", "agle mahine", "اس ماہ", "اگلے ماہ"),
    "exploring": ("just looking", "just checking", "information", "info", "price check", "dekh raha", "dekh rahi", "معلومات"),
}
_PROP = {
    "factory": ("factory", "mill", "industrial", "فیکٹری", "کارخانہ"),
    "farm": ("farm", "tubewell", "tube well", "agricultur", "zameen", "کھیت", "فارم", "ٹیوب ویل"),
    "shop": ("shop", "dukaan", "dukan", "store", "showroom", "plaza", "دکان"),
    "home": ("home", "house", "ghar", "makan", "flat", "گھر", "مکان"),
}
_QUOTE = ("quote", "quotation", "price", "rate", "cost", "estimate", "kitna", "kitni", "کتنا", "قیمت")
_BUY = ("install", "lagwana", "lagwani", "lagwa", "buy", "order", "chahiye", "want", "need", "لگوا", "چاہیے")
_SUPPORT = ("complaint", "not working", "problem", "kharab", "repair", "خراب", "مسئلہ")
_SPAM = ("casino", "crypto", "bitcoin", "click here", "http://", "https://", "viagra", "loan offer", "forex")
_ABUSE = ("idiot", "stupid", "fraud", "bakwas", "ullu")


def normalize_digits(text: str) -> str:
    return text.translate(DIGITS)


def injection_flags(text: str) -> list[str]:
    t = text
    return ["injection_attempt"] if any(p.search(t) for p in _INJECTION) else []


def find_kw(text: str) -> list[float]:
    return [float(m.group(1)) for m in _KW.finditer(normalize_digits(text))]


def find_amounts(text: str) -> list[float]:
    """Every PKR-like amount in the text (k, hazar, lakh, commas, Urdu digits, a few number words)."""
    t = mask_phone_numbers(normalize_digits(text))
    out: list[float] = []
    for m in _AMOUNT.finditer(t):
        tail = t[m.end():].lstrip().lower()
        if not m.group(2) and (tail.startswith(("kw", "kilowatt", "kilo watt", "کلو"))):
            continue  # that is a system size, not money
        val = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").lower()
        out.append(val * _MULT.get(unit, 1.0) if unit else val)
    for m in _WORD_AMOUNT.finditer(t):
        w = re.sub(r"[ -]", " ", m.group(1).lower())
        out.append(_WORDS[w] * _MULT[m.group(2).lower()])
    return out


def detect_language(text: str) -> str:
    arab = len(re.findall(r"[\u0600-\u06FF]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if arab == 0 and latin == 0:
        return "en"
    if latin == 0:
        return "ur"
    words = set(re.findall(r"[a-z]+", text.lower()))
    roman = len(words & _ROMAN) >= 2
    if arab == 0:
        return "roman_ur" if roman else "en"
    ratio = arab / (arab + latin)
    if ratio > 0.7:
        return "ur"
    if ratio < 0.15:
        return "roman_ur" if roman else "en"
    return "mixed"


@lru_cache(maxsize=1)
def load_cities() -> tuple[dict[str, tuple[str, int]], ...]:
    path = Path(__file__).resolve().parent.parent / "data" / "city_tiers.csv"
    names: dict[str, tuple[str, int]] = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            tier = int(row["tier"])
            for n in [row["name"], *filter(None, row["aliases"].split("|"))]:
                names[n.lower()] = (row["name"], tier)
    return (names,)


def find_city(text: str) -> str:
    low = text.lower()
    for key, (canon, _t) in sorted(load_cities()[0].items(), key=lambda kv: -len(kv[0])):
        if key in low:
            return canon
    return ""


def city_tier(city: str | None) -> int:
    if not city:
        return 3
    return load_cities()[0].get(city.strip().lower(), ("", 3))[1]


def _first_hit(low: str, table: dict[str, tuple[str, ...]], default: str) -> str:
    for key, words in table.items():
        if any(w in low for w in words):
            return key
    return default


class RulesExtractor:
    name = "rules"
    version = "rules-v1"

    def extract(self, text: str, ctx: ExtractionContext | None = None) -> Extraction:
        t = normalize_digits(text)
        low = t.lower()
        lang = detect_language(text)
        kws = find_kw(text)
        amounts = [a for a in find_amounts(text) if a >= 1000]
        bill = None
        if amounts and _BILL_WORDS.search(t):
            bill = int(min(max(amounts[0], 0), 5_000_000))
        urgency = _first_hit(low, _URG, "unknown")
        prop = _first_hit(low, _PROP, "unknown")
        flags = injection_flags(text)
        if any(w in low for w in _ABUSE):
            flags.append("abusive")
        if any(w in low for w in _SPAM):
            intent = "spam"
        elif any(w in low for w in _SUPPORT):
            intent = "support"
        elif any(w in low for w in _QUOTE):
            intent = "quote_request"
        elif any(w in low for w in _BUY):
            intent = "purchase"
        else:
            intent = "information" if "?" in t else "other"
        if bill is None:
            budget = "not_stated"
        elif bill >= 60_000:
            budget = "high"
        elif bill >= 20_000:
            budget = "medium"
        else:
            budget = "low"
        if intent == "spam" or "injection_attempt" in flags:
            action = "ignore" if intent == "spam" else "nurture"
        elif urgency == "immediate":
            action = "call_now"
        elif intent in ("quote_request", "purchase"):
            action = "call_today"
        elif intent in ("information", "support"):
            action = "send_info"
        else:
            action = "nurture"
        city = find_city(text)
        if not city and ctx and ctx.city:
            city = ctx.city
        summary = f"{intent.replace('_', ' ').capitalize()} message in {lang.replace('_', ' ')}. Urgency: {urgency.replace('_', ' ')}."
        return Extraction(
            language=lang, intent=intent, urgency=urgency, budget_signal=budget, property_type=prop,
            monthly_bill_pkr=bill, system_size_kw=(kws[0] if kws and 0 < kws[0] <= 5000 else None),
            city=city[:60], red_flags=sorted(set(flags)), summary=summary[:300], suggested_action=action,
            confidence="low",
        )
