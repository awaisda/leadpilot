"""HMAC signing/verification and bearer-token checks."""
from __future__ import annotations

import hashlib
import hmac
import time
from urllib.parse import urlparse

WINDOW_S = 300
LOCALHOST_HOSTS = {"127.0.0.1", "localhost", "::1"}


def is_localhost(url: str) -> bool:
    """Return True iff url's hostname resolves to localhost/loopback."""
    try:
        host = urlparse(url).hostname or ""
        return host.lower() in LOCALHOST_HOSTS
    except Exception:
        return False


def sign(secret: str, timestamp: int | str, event_id: str, raw_body: bytes) -> str:
    msg = f"{timestamp}.{event_id}.".encode() + raw_body
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def signature_headers(secret: str, event_id: str, raw_body: bytes, now: int | None = None) -> dict[str, str]:
    ts = int(now if now is not None else time.time())
    return {"X-LP-Timestamp": str(ts), "X-LP-Event-Id": event_id,
            "X-LP-Signature": "v1=" + sign(secret, ts, event_id, raw_body), "Content-Type": "application/json"}


def verify(secrets: list[str], headers, raw_body: bytes, now: float | None = None) -> tuple[bool, str, str]:
    """Returns (ok, reason, event_id). Verification uses the RAW bytes, before any JSON parsing."""
    ts, eid, sig = headers.get("X-LP-Timestamp", ""), headers.get("X-LP-Event-Id", ""), headers.get("X-LP-Signature", "")
    if not ts or not eid or not sig.startswith("v1="):
        return False, "missing_headers", eid
    try:
        ts_i = int(ts)
    except ValueError:
        return False, "bad_timestamp", eid
    if abs((now if now is not None else time.time()) - ts_i) > WINDOW_S:
        return False, "stale_timestamp", eid
    got = sig[3:]
    if any(hmac.compare_digest(sign(s, ts_i, eid, raw_body), got) for s in secrets if s):
        return True, "ok", eid
    return False, "bad_signature", eid


def bearer_ok(expected: str, header: str) -> bool:
    if not header.lower().startswith("bearer ") or not expected:
        return False
    return hmac.compare_digest(header[7:].strip().encode(), expected.encode())
