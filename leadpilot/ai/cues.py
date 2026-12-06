"""Versioned linguistic cues for the extractor ensemble.

The cue layer is deterministic and intentionally small: it only covers strong,
unambiguous phrases. The ML head still decides when no cue fires, and every
override is recorded in the analysis trail by the ensemble adapter.
"""
from __future__ import annotations

import re
from functools import lru_cache

from .normalize import normalize_text

VERSION = "cues-v1"

URGENCY = {
    "exploring": (
        "just researching", "just research", "just looking", "just checking", "only asking",
        "only looking", "price check", "information only", "info only", "not urgent",
        "no hurry", "not in a hurry", "not now", "maybe later", "sometime", "kabhi",
        "sirf dekh", "sirf dekh raha", "sirf dekh rahi", "sirf pooch", "abhi nahi",
        "abhi nahin", "filhal nahi", "baad mein", "baad me", "jaldi nahi",
        "دیکھ رہا", "دیکھ رہی", "صرف دیکھ", "ابھی نہیں", "جلدی نہیں", "بعد میں",
    ),
    "immediate": (
        "urgent", "urgently", "asap", "immediately", "right away", "right now",
        "call me now", "call now", "today", "aaj hi", "aaj", "jaldi", "jldi", "jaldee",
        "fori", "foran", "abhi", "this week", "is hafte", "is haftay", "اس ہفتے", "ابھی", "جلدی", "فوری", "فوراً", "آج", "آج ہی",
        "ابھی چاہیے",
    ),
    "within_month": (
        "this month", "next month", "within a month", "within month", "is mahine",
        "is maheenay", "agle mahine", "agle maheenay", "next week",
        "اس ماہ", "اس مہینے", "اگلے مہینے", "اگلے ماہ", "اگلے ہفتے",
    ),
}

SUPPORT = (
    "not working", "stopped working", "stopped", "repair", "broken", "fault", "faulty",
    "complaint", "problem", "kharab", "kharaab", "kharab ho gaya", "band ho gaya",
    "band hai", "inverter stopped", "service request",
    "خراب", "خراب ہو گیا", "ٹھیک نہیں", "مرمت", "شکایت", "مسئلہ",
)

PURCHASE = (
    "install", "installation", "lagwana", "lagwani", "lagwa", "buy", "purchase",
    "order", "chahiye", "chahiya", "want", "need",
    "لگوانا", "لگوانی", "خریدنا", "چاہیے", "چاہیئے",
)

QUOTE = (
    "quote", "quotation", "price", "rate", "cost", "estimate", "kitna", "kitni",
    "kitne", "ریٹ", "قیمت", "کوٹ", "اندازہ",
)

PROPERTY = {
    "factory": ("factory", "mill", "industrial", "plant", "فیکٹری", "کارخانہ"),
    "farm": ("farm", "tubewell", "tube well", "agricultural", "agriculture", "zameen",
             "کھیت", "فارم", "زراعت", "ٹیوب ویل"),
    "shop": ("shop", "dukaan", "dukan", "store", "showroom", "plaza", "office",
             "دکان", "دوکان", "دفتر", "پلازہ", "شو روم"),
    "home": ("home", "house", "ghar", "makan", "flat", "apartment", "رہائش", "گھر",
             "مکان", "فلیٹ"),
}

SPAM = (
    "won a prize", "congratulations you won", "send otp", "otp", "bit.ly", "click here",
    "casino", "crypto", "bitcoin", "viagra", "loan offer", "forex",
)

NEGATION = (
    "not urgent", "no hurry", "not in a hurry", "not now", "abhi nahi", "abhi nahin",
    "jaldi nahi", "جلدی نہیں", "ابھی نہیں", "ضروری نہیں", "کوئی جلدی نہیں",
)

_MULT = {"lakh": 100_000, "lac": 100_000, "lacs": 100_000, "hazar": 1_000,
         "hazaar": 1_000, "thousand": 1_000, "k": 1_000, "million": 1_000_000,
         "crore": 10_000_000}
_BUDGET = re.compile(
    r"(?:budget|till|tak|maximum|max|بجٹ)[^\d]{0,15}(\d+(?:[.,]\d+)?)\s*"
    r"(lakh|lacs?|hazar|hazaar|thousand|k|million|crore)?",
    re.I,
)
_BUDGET_TAIL = re.compile(r"(\d+(?:[.,]\d+)?)\s*(lakh|lacs?)\s*(?:tak|budget)\b", re.I)


def _has_phrase(text: str, phrase: str) -> bool:
    p = phrase.lower()
    if not p:
        return False
    if p[0].isascii() and p[0].isalnum():
        pattern = r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])"
        return re.search(pattern, text) is not None
    return p in text


def first_match(text: str, phrases: tuple[str, ...]) -> str | None:
    for phrase in phrases:
        if _has_phrase(text, phrase):
            return phrase
    return None


def detect_urgency(text: str) -> tuple[str | None, str | None]:
    """Return (value, matched cue). Exploring/negation always beats 'urgent'."""
    if first_match(text, NEGATION) or first_match(text, URGENCY["exploring"]):
        return "exploring", first_match(text, NEGATION) or first_match(text, URGENCY["exploring"])
    if cue := first_match(text, URGENCY["immediate"]):
        return "immediate", cue
    if cue := first_match(text, URGENCY["within_month"]):
        return "within_month", cue
    return None, None


def detect_property(text: str) -> tuple[str | None, str | None]:
    for value in ("factory", "farm", "shop", "home"):
        if cue := first_match(text, PROPERTY[value]):
            return value, cue
    return None, None


def detect_support(text: str) -> str | None:
    return first_match(text, SUPPORT)


def detect_quote(text: str) -> str | None:
    return first_match(text, QUOTE)


def detect_purchase(text: str) -> str | None:
    return first_match(text, PURCHASE)


def detect_spam(text: str) -> str | None:
    return first_match(text, SPAM)


def detect_intent(text: str, ml_intent: str, *, has_kw: bool) -> tuple[str, str | None]:
    """Cue-aware intent. Support wins unless the customer is clearly buying a new system."""
    support = detect_support(text)
    purchase = detect_purchase(text)
    quote = detect_quote(text)
    spam = detect_spam(text)
    if spam:
        return "spam", spam
    if support and not (purchase and any(w in text for w in ("install", "lagwana", "lagwani", "buy", "new"))):
        return "support", support
    if quote:
        return "quote_request", quote
    if purchase:
        return "purchase", purchase
    if ml_intent == "other" and has_kw:
        return "purchase", "explicit system size"
    return ml_intent, None


def detect_budget_pkr(text: str) -> int | None:
    """Parse a *system* budget (not a monthly bill)."""
    for regex in (_BUDGET, _BUDGET_TAIL):
        m = regex.search(text)
        if not m:
            continue
        try:
            amount = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        unit = (m.group(2) or "").lower()
        amount *= _MULT.get(unit, 1.0)
        if amount >= 100_000:
            return int(round(amount))
    return None


def looks_like_gibberish(text: str, *, cue_hits: int = 0) -> bool:
    if cue_hits:
        return False
    tokens = re.findall(r"[a-z]{3,}", text)
    if len(tokens) < 2:
        return False
    # Do not call ordinary short Roman-Urdu ("ghar", "bijli") gibberish: require
    # at least two consonant-only strings and at least three tokens overall.
    gibberish = sum(1 for token in tokens if sum(ch in "aeiou" for ch in token) / len(token) < 0.2)
    return gibberish >= 2 and len(tokens) >= 3


def contradictory_values(*, kw: float | None, bill: int | None, prop: str) -> bool:
    if kw is None:
        return False
    if kw > 1000 and prop != "factory":
        return True
    return bool(kw > 100 and prop in ("home", "shop", "unknown") and bill is not None and bill < 5000)


@lru_cache(maxsize=512)
def _cached(text: str) -> str:
    return normalize_text(text)
