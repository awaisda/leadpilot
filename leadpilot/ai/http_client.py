"""Shared local HTTP caller for custom model endpoints (lead extraction and chat).
Enforces:
- localhost only (guard against remote calls with customer PII)
- no redirects (follow_redirects=False)
- timeout deadline
- 64 KB response cap
- JSON decoding and error wrapping
"""
from __future__ import annotations

import time
from urllib.parse import urlparse

import httpx

from ..security import is_localhost
from .base import ProviderError

MAX_BYTES = 64 * 1024


def post_local_http(
    url: str,
    payload: dict,
    *,
    timeout_s: float = 30.0,
    headers: dict[str, str] | None = None,
) -> bytes:
    """Post JSON to a local HTTP model endpoint and stream the response up to MAX_BYTES.

    Enforces localhost-only, follow_redirects=False, timeout, and MAX_BYTES ceiling.
    Raises ProviderError on network, timeout, HTTP, and response size failures.
    """
    if not is_localhost(url):
        host = urlparse(url).hostname or ""
        raise ProviderError("refused", f"endpoint must be localhost (got {host!r})")

    req_headers = dict(headers or {})
    deadline = time.monotonic() + timeout_s

    client = httpx.Client(follow_redirects=False)
    try:
        with client.stream("POST", url, json=payload, headers=req_headers, timeout=httpx.Timeout(timeout_s)) as resp:
            if resp.status_code >= 400:
                raise ProviderError("server_error", f"HTTP {resp.status_code}")
            buf = bytearray()
            for chunk in resp.iter_bytes():
                buf += chunk
                if len(buf) > MAX_BYTES:
                    raise ProviderError("too_large", f">{MAX_BYTES} bytes")
                if time.monotonic() > deadline:
                    raise ProviderError("timeout", "deadline exceeded while reading")
            return bytes(buf)
    except httpx.TimeoutException as e:
        raise ProviderError("timeout", str(e)[:100]) from e
    except httpx.HTTPError as e:
        raise ProviderError("connection", type(e).__name__) from e
    finally:
        client.close()
