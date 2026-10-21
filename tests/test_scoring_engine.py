"""Property tests for the transparent points engine."""
from __future__ import annotations

from dataclasses import dataclass

from leadpilot.scoring.engine import PointsEngine

SCORER = PointsEngine()


@dataclass
class FakeExtraction:
    intent: str = "purchase"
    urgency: str = "unknown"
    budget_signal: str = "not_stated"
    property_type: str = "home"
    monthly_bill_pkr: int | None = None
    system_size_kw: float | None = None
    red_flags: list[str] | None = None


def score(**kw):
    ext = FakeExtraction(**kw)
    return SCORER.score({"urgency": 0, "budget": 0, "city_tier": 3, "completeness": 1.0,
                         "has_email": 1.0}, {}, extraction=ext, hot_t=70, warm_t=40)


def test_missing_urgency_is_neutral_not_low():
    unknown = score(urgency="unknown").score
    exploring = score(urgency="exploring").score
    within = score(urgency="within_month").score
    immediate = score(urgency="immediate").score
    assert exploring < unknown < within < immediate


def test_intent_ordering():
    assert score(intent="purchase").score >= score(intent="quote_request").score
    assert score(intent="quote_request").score >= score(intent="information").score
    assert score(intent="information").score >= score(intent="support").score


def test_bill_and_kw_are_monotonic():
    previous = -1
    for bill in (None, 5_000, 15_000, 30_000, 60_000, 120_000):
        current = score(monthly_bill_pkr=bill).score
        assert current >= previous
        previous = current
    previous = -1
    for kw in (None, 3, 5, 10, 50, 500):
        current = score(system_size_kw=kw).score
        assert current >= previous
        previous = current


def test_factors_are_actual_points():
    result = score(intent="purchase", urgency="immediate", monthly_bill_pkr=85_000)
    joined = " | ".join(result.factors)
    assert "Purchase intent +25" in joined
    assert "Immediate urgency +20" in joined
    assert 0 <= result.score <= 100
