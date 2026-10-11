"""OPTIONAL Claude adapter (off unless 'anthropic' is in EXTRACTOR_CHAIN). Needs: pip install anthropic.
Not exercised by the automated tests (they never call external APIs)."""
from __future__ import annotations

import threading
import time

from ...schemas import Extraction
from ..base import ExtractionContext, ProviderError
from ..prompt import SYSTEM_PROMPT
from ..wrap import wrap


class AnthropicExtractor:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout_s: float = 30.0, daily_cap: int = 500):
        import anthropic  # lazy: optional dependency

        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY is empty")
        self._a = anthropic
        self._client = anthropic.Anthropic(api_key=api_key, max_retries=0)
        self.model, self.version, self.timeout_s, self.cap = model, model, timeout_s, daily_cap
        self.answered_ok = False
        self._day, self._count, self._lock = time.strftime("%Y-%m-%d"), 0, threading.Lock()

    def _budget(self) -> None:
        with self._lock:
            today = time.strftime("%Y-%m-%d")
            if today != self._day:
                self._day, self._count = today, 0
            if self._count >= self.cap:
                raise ProviderError("refused", "LLM_DAILY_CAP reached")
            self._count += 1

    def extract(self, text: str, ctx: ExtractionContext) -> Extraction:
        self._budget()
        a = self._a
        try:
            resp = self._client.messages.parse(
                model=self.model, max_tokens=600, system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": wrap(text)}], output_format=Extraction, timeout=self.timeout_s)
        except a.APITimeoutError as e:
            raise ProviderError("timeout", str(e)[:100]) from e
        except a.APIConnectionError as e:
            raise ProviderError("connection", type(e).__name__) from e
        except a.APIError as e:
            raise ProviderError("server_error", f"{type(e).__name__}") from e
        self.answered_ok = True
        if resp.stop_reason == "refusal":
            raise ProviderError("refused", "model refused")
        if resp.stop_reason == "max_tokens":
            raise ProviderError("bad_json", "truncated at max_tokens")
        if resp.parsed_output is None:
            raise ProviderError("schema_invalid", "no parsed output")
        return resp.parsed_output
