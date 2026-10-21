"""Transparent points-based lead scorer (default).

Design: missing information is neutral, not negative. Every point is traceable
to a rule, so the UI can show the actual points awarded instead of a
counterfactual approximation. The legacy synthetic LR remains available as a
challenger via ``SCORING_ENGINE=legacy``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..schemas import Extraction

INTENT_POINTS = {"purchase": 25, "quote_request": 20, "information": 6,
                 "support": 2, "spam": 0, "other": 0}
URGENCY_POINTS = {"immediate": 20, "within_month": 14, "unknown": 8, "exploring": 4}
BUDGET_POINTS = {"high": 10, "medium": 6, "low": 2, "not_stated": 4}
PROPERTY_POINTS = {"factory": 5, "farm": 4, "shop": 3, "home": 2, "unknown": 0}
LOCATION_POINTS = {1: 5, 2: 3, 3: 2}


@dataclass
class ScoreResult:
    score: int
    label: str
    p_hot: float
    factors: list[str]
    caps: list[str] = field(default_factory=list)
    needs_review: bool = False


def to_label(score: int, hot_t: int, warm_t: int) -> str:
    return "hot" if score >= hot_t else "warm" if score >= warm_t else "cold"


def _bill_points(bill: int | None) -> float:
    if not bill:
        return 0.0
    return round(min(15.0, 15.0 * math.log1p(bill) / math.log1p(200_000)), 1)


def _kw_points(kw: float | None) -> float:
    if not kw:
        return 0.0
    return round(min(10.0, 10.0 * math.log1p(kw) / math.log1p(100)), 1)


class PointsEngine:
    """Explainable scorer. ``predict_proba`` exists only for protocol parity."""

    version = "points-v2"
    is_points_engine = True

    def predict_proba(self, feats: dict) -> dict[str, float]:
        urgency = {0: "unknown", 1: "exploring", 2: "within_month", 3: "immediate"}.get(
            int(feats.get("urgency", 0)), "unknown")
        budget = {0: "not_stated", 1: "low", 2: "medium", 3: "high"}.get(
            int(feats.get("budget", 0)), "not_stated")
        score = (URGENCY_POINTS[urgency] + BUDGET_POINTS[budget]) / 100
        return {"hot": score, "warm": 0.0, "cold": max(0.0, 1 - score)}

    def score(
        self,
        feats: dict,
        resolved: dict,
        *,
        extraction: Extraction | None = None,
        injection: bool = False,
        hot_t: int = 70,
        warm_t: int = 40,
    ) -> ScoreResult:
        intent = extraction.intent if extraction else "other"
        urgency = extraction.urgency if extraction else "unknown"
        budget = extraction.budget_signal if extraction else "not_stated"
        prop = extraction.property_type if extraction else "unknown"
        bill = extraction.monthly_bill_pkr if extraction else resolved.get("bill")
        kw = extraction.system_size_kw if extraction else None
        city_tier = int(feats.get("city_tier", 3))
        has_email = bool(feats.get("has_email", 0))
        completeness = float(feats.get("completeness", 0) or 0)

        factors: list[tuple[float, str]] = []

        def add(points: float, label: str) -> None:
            if points:
                factors.append((points, f"{label} +{points:g}"))

        add(INTENT_POINTS.get(intent, 0), f"{intent.replace('_', ' ').title()} intent")
        add(URGENCY_POINTS.get(urgency, 8), f"{urgency.replace('_', ' ').title()} urgency")
        bill_pts = _bill_points(bill)
        kw_pts = _kw_points(kw)
        prop_pts = PROPERTY_POINTS.get(prop, 0)
        add(bill_pts, f"Monthly bill PKR {bill:,.0f}" if bill else "")
        add(kw_pts, f"System size {kw:g} kW" if kw else "")
        add(prop_pts, f"{prop.title()} property")
        add(BUDGET_POINTS.get(budget, 4), f"{budget.replace('_', ' ').title()} budget")
        reach = 4 + (2 if has_email else 0) + (2 if city_tier in (1, 2) else 0) + (2 if completeness >= 0.8 else 0)
        add(reach, "Reachable profile")
        add(LOCATION_POINTS.get(city_tier, 2), f"City tier {city_tier}")

        total = min(100, int(round(sum(p for p, _ in factors))))

        caps: list[str] = []
        cap_values: list[int] = []
        review = False
        flags = set(extraction.red_flags or []) if extraction else set()
        if injection or "injection_attempt" in flags:
            caps.append("injection_attempt")
            cap_values.append(min(69, hot_t - 1))
            review = True
        for flag in ("scam_phishing", "abusive", "gibberish", "contradictory"):
            if flag in flags:
                caps.append(flag)
                cap_values.append(warm_t - 1)
                review = True
        if intent == "spam":
            caps.append("spam")
            cap_values.append(warm_t - 1)
        if intent == "support":
            caps.append("support")
            cap_values.append(min(69, hot_t - 1))

        if cap_values:
            total = min(total, *cap_values)
        label = to_label(total, hot_t, warm_t)
        ordered = [text for _, text in sorted(factors, key=lambda item: -item[0]) if text][:4]
        return ScoreResult(
            score=total,
            label=label,
            p_hot=round(total / 100, 3),
            factors=ordered,
            caps=caps,
            needs_review=review,
        )
