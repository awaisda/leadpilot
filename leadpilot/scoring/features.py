"""Feature builder. Form fields outrank model-extracted fields."""
from __future__ import annotations

import math

from ..ai.fallback import city_tier
from ..schemas import Extraction

BAND_MID = {"under_10k": 7_500, "10_20k": 15_000, "20_40k": 30_000, "40_80k": 60_000, "over_80k": 100_000}
URGENCY = {"unknown": 0, "exploring": 1, "within_month": 2, "immediate": 3}
BUDGET = {"not_stated": 0, "low": 1, "medium": 2, "high": 3}
PROPS = ("home", "shop", "factory", "farm", "unknown")
FEATURES = ["log_bill", "urgency", "budget", "prop_home", "prop_shop", "prop_factory", "prop_farm", "prop_unknown",
            "city_tier", "completeness", "has_email"]
GROUPS = {
    "bill": ["log_bill"], "urgency": ["urgency"], "budget": ["budget"],
    "property": [f"prop_{p}" for p in PROPS], "city": ["city_tier"], "completeness": ["completeness"],
    "email": ["has_email"],
}


def build_features(form: dict, ext: Extraction) -> tuple[dict, bool, dict]:
    """Returns (features, needs_review, resolved) where resolved holds human-readable resolved values."""
    needs_review = False
    bill_form = BAND_MID.get(form.get("bill_band") or "")
    bill_ext = ext.monthly_bill_pkr or None
    if bill_form and bill_ext and max(bill_form, bill_ext) / min(bill_form, bill_ext) > 2:
        needs_review = True  # disagree by more than 2x: trust the form
    bill = bill_form or bill_ext
    prop = form.get("property_type") or (ext.property_type if ext.property_type != "unknown" else None) or "unknown"
    city = form.get("city") or ext.city or None
    present = 2 + (city is not None) + (bill is not None) + (prop != "unknown")  # name + phone always present
    feats = {
        "log_bill": math.log1p(bill) if bill else float("nan"),
        "urgency": URGENCY[ext.urgency], "budget": BUDGET[ext.budget_signal],
        **{f"prop_{p}": 1.0 if p == prop else 0.0 for p in PROPS},
        "city_tier": city_tier(city), "completeness": present / 5, "has_email": 1.0 if form.get("email") else 0.0,
    }
    return feats, needs_review, {"bill": bill, "property": prop, "city": city}
