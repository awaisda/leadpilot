"""JSON-first parsing, normalisation and the number-grounding check."""
from __future__ import annotations

import json

from pydantic import ValidationError

from ..schemas import ENUM_FIELDS, Extraction
from .base import ProviderError
from .fallback import _PROP, find_amounts, find_kw, load_cities


def _num(v, lo, hi, cast):
    try:
        x = cast(v)
    except (TypeError, ValueError):
        return None
    return x if lo <= x <= hi else None


def normalize_dict(raw: dict) -> dict:
    """Lower-case enums, truncate free text, null implausible numbers. Never rejects."""
    d = dict(raw)
    for k in ENUM_FIELDS:
        if isinstance(d.get(k), str):
            d[k] = d[k].strip().lower()
    if isinstance(d.get("red_flags"), list):
        d["red_flags"] = [str(x).strip().lower() for x in d["red_flags"]]
    for k, n in (("summary", 300), ("city", 60)):
        if isinstance(d.get(k), str):
            d[k] = d[k].strip()[:n]
    if "monthly_bill_pkr" in d and d["monthly_bill_pkr"] is not None:
        d["monthly_bill_pkr"] = _num(d["monthly_bill_pkr"], 0, 5_000_000, lambda x: int(float(x)))
    if "system_size_kw" in d and d["system_size_kw"] is not None:
        d["system_size_kw"] = _num(d["system_size_kw"], 0, 5000, float)
    return d


def parse_extraction(content: str) -> Extraction:
    """json.loads FIRST so broken JSON is bad_json; then Pydantic so wrong fields are schema_invalid."""
    try:
        data = json.loads(content)
    except (ValueError, TypeError) as e:
        raise ProviderError("bad_json", str(e)[:120]) from e
    if not isinstance(data, dict):
        raise ProviderError("schema_invalid", "top-level JSON is not an object")
    try:
        return Extraction.model_validate(normalize_dict(data))
    except ValidationError as e:
        raise ProviderError("schema_invalid", "; ".join(f"{'.'.join(map(str, x['loc']))}:{x['type']}" for x in e.errors())[:200]) from e


def _close(value: float, candidates: list[float], tol: float = 0.10) -> bool:
    return any(abs(c - value) <= tol * max(value, 1e-9) for c in candidates)


def apply_grounding(ext: Extraction, text: str) -> tuple[Extraction, bool]:
    """A number or entity the model reports must appear in the message. Otherwise null it and flag review."""
    needs_review = False
    update: dict = {}
    if ext.monthly_bill_pkr is not None and not _close(ext.monthly_bill_pkr, find_amounts(text)):
        update["monthly_bill_pkr"] = None
        needs_review = True
    if ext.system_size_kw is not None and not _close(ext.system_size_kw, find_kw(text)):
        update["system_size_kw"] = None
        needs_review = True
    if ext.city:
        low_text = text.lower()
        low_city = ext.city.strip().lower()
        cities_map = load_cities()[0]
        # Valid if city name appears in text, or if text matches any alias of this city
        city_hit = low_city in low_text
        if not city_hit:
            # check if an alias appears in text or city maps to an alias in text
            for alias_key, (canon, _tier) in cities_map.items():
                if (canon.lower() == low_city or alias_key == low_city) and alias_key in low_text:
                    city_hit = True
                    break
        if not city_hit:
            update["city"] = ""
            needs_review = True
    if ext.property_type and ext.property_type != "unknown":
        low_text = text.lower()
        prop_words = _PROP.get(ext.property_type, ())
        if not any(w in low_text for w in prop_words):
            update["property_type"] = "unknown"
            needs_review = True
    return (ext.model_copy(update=update) if update else ext), needs_review
