"""Ensemble extractor: ML proposal + deterministic cues + grounded numbers.

Rules are no longer a mere fallback. Strong, unambiguous cues (Urdu, Roman Urdu
and English) can override a head, numbers stay grounded, and the resulting
confidence is derived from agreement instead of a keyword guess.
"""
from __future__ import annotations

import logging

from ..schemas import Extraction
from . import cues
from .adapters.ml_extractor_adapter import MLExtractorAdapter
from .base import ExtractionContext, ProviderError
from .fallback import RulesExtractor, detect_language, find_city
from .normalize import model_text

log = logging.getLogger("leadpilot.ai.ensemble")

_BUDGET_FROM_BILL = ((60_000, "high"), (20_000, "medium"), (0, "low"))


def budget_from_bill(bill: int | None) -> str | None:
    if bill is None:
        return None
    for floor, value in _BUDGET_FROM_BILL:
        if bill >= floor:
            return value
    return "low"


def _summary(ext: Extraction, *, has_system_budget: bool) -> str:
    who = {"home": "Homeowner", "shop": "Shop owner", "factory": "Factory owner",
           "farm": "Farm owner"}.get(ext.property_type, "Customer")
    bits = [who + (f" in {ext.city}" if ext.city else "")]
    if ext.system_size_kw:
        bits.append(f"asking for a {ext.system_size_kw:g} kW system")
    if ext.monthly_bill_pkr:
        bits.append(f"monthly bill PKR {ext.monthly_bill_pkr:,.0f}")
    elif has_system_budget:
        bits.append("has a system budget in mind")
    if ext.urgency == "immediate":
        bits.append("needs a response now")
    elif ext.urgency == "within_month":
        bits.append("wants to move within a month")
    elif ext.urgency == "exploring":
        bits.append("is still exploring")
    if ext.intent == "support":
        bits.append("needs support with existing equipment")
    text = "; ".join(bits) + "."
    return text[:300]


def _action(intent: str, urgency: str, flags: set[str]) -> str:
    if intent == "spam" or flags & {"scam_phishing", "abusive", "gibberish"}:
        return "ignore"
    if urgency == "immediate":
        return "call_today" if "injection_attempt" in flags else "call_now"
    if intent in ("purchase", "quote_request"):
        return "call_today"
    if intent in ("information", "support"):
        return "send_info"
    return "nurture"


class EnsembleExtractor:
    """Chain adapter. Name is ``ensemble`` so it can be configured explicitly."""

    name = "ensemble"
    version = cues.VERSION

    def __init__(self, artifact_path):
        self._ml = MLExtractorAdapter(artifact_path)
        self._rules = RulesExtractor()
        self.version = f"{cues.VERSION}+{self._ml.version}"

    def extract(self, text: str, ctx: ExtractionContext | None = None) -> Extraction:
        norm = model_text(text)
        ctx = ctx or ExtractionContext()
        ml: Extraction | None = None
        try:
            ml = self._ml.extract(norm, ctx)
        except ProviderError as exc:  # keep cues usable even if the artifact is unhappy
            log.warning("ensemble: ML head unavailable (%s); using cues + rules", exc.kind)
        rules = self._rules.extract(norm, ctx)
        base = ml or rules

        urgency, urgency_cue = cues.detect_urgency(norm)
        prop, property_cue = cues.detect_property(norm)
        intent, intent_cue = cues.detect_intent(norm, base.intent, has_kw=base.system_size_kw is not None)
        support_cue = cues.detect_support(norm)
        if support_cue and intent != "purchase":
            intent = "support"

        bill = base.monthly_bill_pkr if base.monthly_bill_pkr is not None else rules.monthly_bill_pkr
        kw = base.system_size_kw if base.system_size_kw is not None else rules.system_size_kw
        city = base.city or rules.city or (ctx.city or "")

        system_budget = cues.detect_budget_pkr(norm)
        if bill is not None:
            budget = budget_from_bill(bill)
        elif system_budget is not None:
            budget = "high"
        elif base.budget_signal != "not_stated":
            budget = base.budget_signal
        else:
            budget = rules.budget_signal

        flags = set(base.red_flags) | set(rules.red_flags)
        spam_cue = cues.detect_spam(norm)
        if spam_cue:
            flags.add("scam_phishing")
        cue_hits = sum(bool(x) for x in (urgency_cue, property_cue, intent_cue, support_cue))
        if cues.looks_like_gibberish(text.lower(), cue_hits=cue_hits):
            flags.add("gibberish")
        if cues.contradictory_values(kw=kw, bill=bill, prop=prop or base.property_type):
            flags.add("contradictory")

        confidence = "high"
        if ml is None:
            confidence = "medium"
        else:
            disagreements = sum((
                bool(urgency and ml.urgency not in (urgency, "unknown")),
                bool(prop and ml.property_type not in (prop, "unknown")),
                bool(intent_cue and ml.intent != intent),
            ))
            if disagreements >= 2:
                confidence = "low"
            elif disagreements == 1 or not cue_hits:
                confidence = "medium"

        ext = Extraction(
            language=base.language or detect_language(norm),
            intent=intent,
            urgency=urgency or (base.urgency if base.urgency != "unknown" else rules.urgency),
            budget_signal=budget,
            property_type=prop or (base.property_type if base.property_type != "unknown" else rules.property_type),
            monthly_bill_pkr=bill,
            system_size_kw=kw,
            city=(city or find_city(norm) or "")[:60],
            red_flags=sorted(flags),
            summary="",
            suggested_action=_action(intent, urgency or base.urgency, flags),
            confidence=confidence,
        )
        ext.summary = _summary(ext, has_system_budget=system_budget is not None)
        return ext
