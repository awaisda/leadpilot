"""Your model served over local HTTP. Dialects: ollama (/api/chat), openai (/v1/chat/completions), plain.
Enforces: localhost only, no redirects, total deadline, 64 KB response cap, JSON-first parsing."""
from __future__ import annotations

import json
import time
from urllib.parse import urlparse

import httpx

from ...schemas import Extraction
from ...security import is_localhost
from ..base import ExtractionContext, ProviderError
from ..prompt import build_messages
from ..validators import parse_extraction

MAX_BYTES = 64 * 1024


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
        self._client = httpx.Client(follow_redirects=False)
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

    def _read(self, resp: httpx.Response, deadline: float) -> bytes:
        buf = bytearray()
        for chunk in resp.iter_bytes():
            buf += chunk
            if len(buf) > MAX_BYTES:
                raise ProviderError("too_large", f">{MAX_BYTES} bytes")
            if time.monotonic() > deadline:
                raise ProviderError("timeout", "deadline exceeded while reading")
        return bytes(buf)

    def extract(self, text: str, ctx: ExtractionContext) -> Extraction:
        deadline = time.monotonic() + self.timeout_s
        try:
            with self._client.stream("POST", self.url, json=self._body(text, ctx),
                                     timeout=httpx.Timeout(self.timeout_s)) as resp:
                if resp.status_code >= 400:
                    raise ProviderError("server_error", f"HTTP {resp.status_code}")
                raw = self._read(resp, deadline)
        except httpx.TimeoutException as e:
            raise ProviderError("timeout", str(e)[:100]) from e
        except httpx.HTTPError as e:
            raise ProviderError("connection", type(e).__name__) from e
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
