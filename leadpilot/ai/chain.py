"""Ordered extractor chain: first valid answer wins; rules always last and never fail."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from ..config import Settings
from ..schemas import Extraction
from .base import ExtractionContext, Extractor, ProviderError
from .fallback import RulesExtractor, injection_flags
from .prompt import PROMPT_VERSION
from .validators import apply_grounding

log = logging.getLogger("leadpilot.ai")
RETRYABLE = {"timeout", "connection", "server_error"}


@dataclass
class ChainResult:
    extraction: Extraction
    source: str
    model: str
    trail: list[dict] = field(default_factory=list)
    needs_review: bool = False
    latency_ms: int = 0
    prompt_version: str = PROMPT_VERSION


_DEFAULT_HTTP_URL = "http://127.0.0.1:11434/api/chat"
_MISSING_HTTP_SIGNALS = {"", "http://127.0.0.1:11434/api/chat", "http://localhost:11434/api/chat"}


def _custom_http_configured(settings: Settings) -> bool:
    """Return True only if the custom_http adapter has a real endpoint configured."""
    url = (settings.custom_http_url or "").strip()
    # A non-default URL means the user explicitly pointed it somewhere
    if url and url not in _MISSING_HTTP_SIGNALS:
        return True
    # The default Ollama URL is acceptable if a model name was set (meaning Ollama is expected)
    if url in _MISSING_HTTP_SIGNALS and settings.custom_http_model:
        return True
    return False


def build_adapters(settings: Settings) -> list[Extractor]:
    adapters: list[Extractor] = []
    for name in settings.extractor_chain:
        if name == "custom_http":
            if not _custom_http_configured(settings):
                log.warning(
                    "custom_http is in EXTRACTOR_CHAIN but no model URL/name is configured "
                    "(CUSTOM_HTTP_URL=%s, CUSTOM_HTTP_MODEL=%s). "
                    "Removing custom_http from chain — using rules fallback only. "
                    "Set CUSTOM_HTTP_URL and CUSTOM_HTTP_MODEL in .env to enable it.",
                    settings.custom_http_url, settings.custom_http_model or "(empty)",
                )
                continue  # skip this adapter
            from .adapters.custom_http import CustomHttpExtractor
            adapters.append(CustomHttpExtractor(settings.custom_http_url, settings.custom_http_dialect,
                                                settings.custom_http_model, settings.model_timeout_s))
        elif name == "custom_inprocess":
            from .adapters.custom_inprocess import CustomInProcessExtractor
            adapters.append(CustomInProcessExtractor(settings.custom_extractor, settings.model_timeout_s))
        elif name == "anthropic":
            from .adapters.anthropic_adapter import AnthropicExtractor
            adapters.append(AnthropicExtractor(settings.anthropic_api_key, settings.anthropic_model,
                                               settings.model_timeout_s, settings.llm_daily_cap))
        elif name == "ml_extractor":
            from .adapters.ml_extractor_adapter import MLExtractorAdapter
            adapters.append(MLExtractorAdapter(settings.ml_extractor_path))
        elif name == "ensemble":
            from .ensemble import EnsembleExtractor
            try:
                adapters.append(EnsembleExtractor(settings.ml_extractor_path))
            except Exception as exc:
                log.error("ensemble adapter unavailable (%s); falling back to rules. "
                          "Run `python -m leadpilot check-env` to diagnose.", exc)
                continue
        elif name == "rules":
            adapters.append(RulesExtractor())
        else:
            raise ValueError(f"unknown extractor adapter: {name}")
    if not adapters or adapters[-1].name != "rules":
        adapters = [a for a in adapters if a.name != "rules"] + [RulesExtractor()]
    return adapters


def _hybrid(model_ext: Extraction, rules_ext: Extraction) -> tuple[Extraction, bool]:
    disagree = False
    upd = {}
    for f in ("monthly_bill_pkr", "system_size_kw", "city", "property_type"):
        mv, rv = getattr(model_ext, f), getattr(rules_ext, f)
        meaningful_rv = rv not in (None, "", "unknown")
        meaningful_mv = mv not in (None, "", "unknown")

        if meaningful_rv and meaningful_mv:
            if f in ("monthly_bill_pkr", "system_size_kw"):
                # Numeric tolerance check (10%)
                is_close = abs(float(mv) - float(rv)) <= 0.10 * max(float(rv), 1e-9)
                if not is_close:
                    disagree = True
            elif f == "city":
                if str(mv).strip().lower() != str(rv).strip().lower():
                    disagree = True
            else:
                if mv != rv:
                    disagree = True

        if meaningful_rv:
            upd[f] = rv
        elif meaningful_mv:
            upd[f] = mv
        else:
            upd[f] = rv
    return model_ext.model_copy(update=upd), disagree


def derive_action(action: str, *, intent: str, red_flags: list[str]) -> str:
    """Guard layer for suggested_action.
    - intent == 'spam' or flags include abusive/scam_phishing/gibberish -> 'ignore'
    - injection_attempt -> keep adapter's action but downgrade call_now to call_today
    - otherwise -> keep adapter's action
    """
    flags = set(red_flags)
    if intent == "spam" or any(f in flags for f in ("abusive", "scam_phishing", "gibberish")):
        return "ignore"
    if "injection_attempt" in flags:
        return "call_today" if action == "call_now" else action
    return action


def run_chain(adapters: list[Extractor], text: str, ctx: ExtractionContext, *, hybrid: bool = False) -> ChainResult:
    t_start = time.perf_counter()
    trail: list[dict] = []
    failed_before = False
    rules = RulesExtractor()
    for ad in adapters:
        tries = 0
        while True:
            tries += 1
            t0 = time.perf_counter()
            try:
                ext = ad.extract(text, ctx)
            except ProviderError as e:
                trail.append({"adapter": ad.name, "result": e.kind, "detail": e.detail[:120],
                              "ms": int((time.perf_counter() - t0) * 1000)})
                if (e.kind in RETRYABLE and tries == 1 and ad.name == "custom_http"
                        and getattr(ad, "answered_ok", False)):
                    continue  # one retry, only if this server has answered before
                failed_before = True
                break
            except Exception as e:  # an adapter bug must never lose a lead
                log.exception("adapter %s crashed", ad.name)
                trail.append({"adapter": ad.name, "result": "server_error", "detail": f"crash {type(e).__name__}",
                              "ms": int((time.perf_counter() - t0) * 1000)})
                failed_before = True
                break
            trail_entry = {"adapter": ad.name, "result": "ok", "ms": int((time.perf_counter() - t0) * 1000)}
            trail.append(trail_entry)
            needs_review = failed_before
            if ad.name != "rules":
                ext, grounded_flag = apply_grounding(ext, text)
                needs_review = needs_review or grounded_flag
                if hybrid:
                    ext, disagree = _hybrid(ext, rules.extract(text, ctx))
                    needs_review = needs_review or disagree
            flags = sorted(set(ext.red_flags) | set(injection_flags(text)))  # rule-based flags apply to EVERY lead
            if flags != sorted(ext.red_flags):
                ext = ext.model_copy(update={"red_flags": flags})
            if flags:
                needs_review = True

            # derive_action GUARD layer
            original_action = ext.suggested_action
            trail_entry["model_suggested_action"] = original_action
            guarded_action = derive_action(original_action, intent=ext.intent, red_flags=ext.red_flags)
            if guarded_action != original_action:
                ext = ext.model_copy(update={"suggested_action": guarded_action})

            return ChainResult(ext, ad.name, getattr(ad, "version", ad.name), trail, needs_review,
                               int((time.perf_counter() - t_start) * 1000))
    raise RuntimeError("chain exhausted; rules must be the last adapter")  # unreachable via build_adapters
