"""Your model served over local HTTP. Dialects: ollama (/api/chat), openai (/v1/chat/completions), plain.
Enforces: localhost only, no redirects, total deadline, 64 KB response cap, JSON-first parsing."""
from __future__ import annotations

import json
from urllib.parse import urlparse

from ...schemas import Extraction
from ...security import is_localhost
from ..base import ExtractionContext, ProviderError
from ..http_client import post_local_http
from ..prompt import build_messages
from ..validators import parse_extraction


class CustomHttpExtractor:
    name = "custom_http"

    def __init__(self, url: str, dialect: str = "ollama", model: str = "", timeout_s: float = 30.0):
        if not is_localhost(url):
            host = urlparse(url).hostname or ""
            raise ValueError(f"custom_http only talks to localhost (got {host!r})")
        if dialect not in ("ollama", "openai", "plain"):
            raise ValueError("dialect must be ollama, openai or plain")
        self.url, self.dialect, self.model, self.timeout_s = url, dialect, model, timeout_s
        self.version = f"{dialect}:{model or 'default'}"
        self.answered_ok = False
        self._schema = Extraction.model_json_schema()

    def _body(self, text: str, ctx: ExtractionContext) -> dict:
        msgs = build_messages(text, ctx)
        if self.dialect == "ollama":
            return {"model": self.model, "messages": msgs, "format": self._schema, "stream": False,
                    "options": {"temperature": 0}}
        if self.dialect == "openai":
            return {"model": self.model, "messages": msgs, "temperature": 0,
                    "response_format": {"type": "json_schema",
                                        "json_schema": {"name": "extraction", "schema": self._schema, "strict": True}}}
        return {"text": text, "city": ctx.city, "bill_band": ctx.bill_band, "property_type": ctx.property_type}

    def extract(self, text: str, ctx: ExtractionContext) -> Extraction:
        raw = post_local_http(self.url, self._body(text, ctx), timeout_s=self.timeout_s)
        self.answered_ok = True
        try:
            envelope = json.loads(raw)
        except ValueError as e:
            raise ProviderError("bad_json", "response body is not JSON") from e
        try:
            if self.dialect == "ollama":
                content = envelope["message"]["content"]
            elif self.dialect == "openai":
                content = envelope["choices"][0]["message"]["content"]
            else:
                content = json.dumps(envelope)
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError("schema_invalid", "unexpected response envelope") from e
        return parse_extraction(content if isinstance(content, str) else json.dumps(content))
