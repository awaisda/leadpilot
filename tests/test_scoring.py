import json
import math
from pathlib import Path

import pytest

from leadpilot.ai.fallback import RulesExtractor
from leadpilot.scoring.features import BAND_MID, FEATURES, build_features
from leadpilot.scoring.generator import generate
from leadpilot.scoring.model import SyntheticScorer, evaluate, score_lead, to_label


@pytest.fixture
def scorer(settings):
    return SyntheticScorer(settings.scorer_path)


def base(**kw):
    f = {"log_bill": math.log1p(30000), "urgency": 1, "budget": 1, "prop_home": 1.0, "prop_shop": 0.0, "prop_factory": 0.0,
         "prop_farm": 0.0, "prop_unknown": 0.0, "city_tier": 2, "completeness": 0.8, "has_email": 1.0}
    f.update(kw)
    return f


def sc(scorer, feats, injection=False):
    return score_lead(scorer, feats, {"bill": 30000, "property": "home"}, injection=injection, hot_t=70, warm_t=40)


def test_monotonic_in_bill_urgency_and_budget(scorer):
    for u in range(4):
        scores = [sc(scorer, base(log_bill=math.log1p(b), urgency=u)).score for b in (5000, 10000, 20000, 40000, 80000, 150000)]
        assert scores == sorted(scores), scores
    for b in (10000, 50000, 120000):
        scores = [sc(scorer, base(log_bill=math.log1p(b), urgency=u)).score for u in range(4)]
        assert scores == sorted(scores), scores
    assert sc(scorer, base(budget=0)).score <= sc(scorer, base(budget=3)).score


def test_label_thresholds_and_injection_cap(scorer):
    best = base(log_bill=math.log1p(150000), urgency=3, budget=3, prop_home=0.0, prop_factory=1.0, city_tier=1, completeness=1.0)
    hot = sc(scorer, best)
    assert hot.label == "hot" and hot.score >= 70
    capped = sc(scorer, best, injection=True)
    assert capped.score <= 69 and capped.label != "hot"
    worst = sc(scorer, base(log_bill=math.log1p(3000), urgency=0, budget=0, completeness=0.4, city_tier=3))
    assert worst.label == "cold"
    assert (to_label(70, 70, 40), to_label(69, 70, 40), to_label(40, 70, 40), to_label(39, 70, 40)) == ("hot", "warm", "warm", "cold")


def test_factors_are_readable_and_sorted(scorer):
    r = sc(scorer, base(urgency=3))
    assert 1 <= len(r.factors) <= 3 and all("(" in f for f in r.factors)


def test_build_features_form_outranks_model_and_flags_disagreement():
    ext = RulesExtractor().extract("bill 20 hazar, shop in Multan, abhi lagwana hai")
    feats, review, res = build_features({"bill_band": "over_80k", "property_type": "home", "city": "Karachi", "email": "x@y.z"}, ext)
    assert res["property"] == "home" and res["city"] == "Karachi" and res["bill"] == BAND_MID["over_80k"]
    assert review  # form says >80k, text says 20k: more than 2x apart
    assert feats["has_email"] == 1.0 and feats["city_tier"] == 1 and set(feats) == set(FEATURES)
    f2, review2, _ = build_features({}, ext)
    assert not review2 and f2["city_tier"] == 2 and abs(f2["log_bill"] - math.log1p(20000)) < 1e-9


def test_generator_is_seeded_and_balanced():
    a, ya = generate(2000, seed=3)
    b, yb = generate(2000, seed=3)
    assert a.equals(b) and ya.equals(yb)
    share = ya.value_counts(normalize=True)
    assert 0.12 < share["hot"] < 0.28 and a["log_bill"].isna().mean() > 0.2


def test_trained_artifact_is_in_the_plausible_range(settings):
    m = json.loads(Path(settings.scorer_path).with_suffix(".metrics.json").read_text())
    assert 0.75 < m["roc_auc_hot"] < 0.97 and "Synthetic" in m["caveat"]


def test_pipeline_evaluation_reports_gap_to_oracle():
    rep = evaluate(n=3000)
    assert rep["plausible"] and 0 <= rep["gap_to_oracle"] < 0.08
    assert rep["sweeps_auc_hot"]["label_noise_0"] > rep["sweeps_auc_hot"]["label_noise_20"]


# ---------------------------------------------------------------------------
# Task 1.2: Scorer Caps & needs_review tests
# ---------------------------------------------------------------------------

class TestScorerCaps:
    @pytest.fixture
    def hot_feats(self):
        return base(
            log_bill=math.log1p(150000),
            urgency=3,
            budget=3,
            prop_home=0.0,
            prop_factory=1.0,
            city_tier=1,
            completeness=1.0,
        )

    def _make_ext(self, *, intent="purchase", red_flags=None):
        from leadpilot.schemas import Extraction
        return Extraction(
            language="en",
            intent=intent,
            urgency="immediate",
            budget_signal="high",
            property_type="factory",
            monthly_bill_pkr=150000,
            system_size_kw=20.0,
            city="Lahore",
            red_flags=red_flags or [],
            summary="Factory in Lahore requiring solar setup.",
            suggested_action="call_now",
            confidence="high",
        )

    def test_no_flags_unchanged(self, scorer, hot_feats):
        ext = self._make_ext(red_flags=[])
        res = score_lead(scorer, hot_feats, {"bill": 150000, "property": "factory"}, extraction=ext, hot_t=70, warm_t=40)
        assert res.score >= 70
        assert res.label == "hot"
        assert res.caps == []
        assert res.needs_review is False

    def test_injection_cap_and_review(self, scorer, hot_feats):
        ext = self._make_ext(red_flags=["injection_attempt"])
        res = score_lead(scorer, hot_feats, {"bill": 150000, "property": "factory"}, extraction=ext, hot_t=70, warm_t=40)
        assert res.score == 69
        assert res.label == "warm"
        assert "injection_attempt" in res.caps
        assert res.needs_review is True

    @pytest.mark.parametrize("flag", ["scam_phishing", "abusive", "gibberish"])
    def test_flag_caps_to_warm_threshold_minus_one(self, scorer, hot_feats, flag):
        ext = self._make_ext(red_flags=[flag])
        res = score_lead(scorer, hot_feats, {"bill": 150000, "property": "factory"}, extraction=ext, hot_t=70, warm_t=40)
        assert res.score == 39  # warm_t (40) - 1
        assert res.label == "cold"
        assert flag in res.caps
        assert res.needs_review is True

    def test_intent_spam_cap(self, scorer, hot_feats):
        ext = self._make_ext(intent="spam", red_flags=[])
        res = score_lead(scorer, hot_feats, {"bill": 150000, "property": "factory"}, extraction=ext, hot_t=70, warm_t=40)
        assert res.score == 39
        assert res.label == "cold"
        assert "spam" in res.caps
        assert res.needs_review is False  # rules-detected spam has needs_review=False

    def test_intent_support_cap(self, scorer, hot_feats):
        ext = self._make_ext(intent="support", red_flags=[])
        res = score_lead(scorer, hot_feats, {"bill": 150000, "property": "factory"}, extraction=ext, hot_t=70, warm_t=40)
        assert res.score == 69
        assert res.label == "warm"
        assert "support" in res.caps
        assert res.needs_review is False  # support has needs_review=False

    def test_injection_plus_scam_lowest_wins_both_recorded(self, scorer, hot_feats):
        ext = self._make_ext(red_flags=["injection_attempt", "scam_phishing"])
        res = score_lead(scorer, hot_feats, {"bill": 150000, "property": "factory"}, extraction=ext, hot_t=70, warm_t=40)
        assert res.score == 39  # lowest wins (39 vs 69)
        assert res.label == "cold"
        assert "injection_attempt" in res.caps
        assert "scam_phishing" in res.caps
        assert res.needs_review is True

    def test_support_stays_warm_capable(self, scorer):
        # A lead with solid features that normally scores warm (~50-60, above warm_t=40)
        warm_feats = base(log_bill=math.log1p(80000), urgency=2, budget=2, city_tier=1, completeness=1.0)
        ext = self._make_ext(intent="support", red_flags=[])
        res = score_lead(scorer, warm_feats, {"bill": 80000, "property": "home"}, extraction=ext, hot_t=70, warm_t=40)
        assert 40 <= res.score <= 69
        assert res.label == "warm"
        assert "support" in res.caps
        assert res.needs_review is False


