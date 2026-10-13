"""Local Q&A chat functionality powered by the shared local HTTP client.
Enforces:
- Local-only by design (protects customer PII)
- Dialects: ollama, openai, openai_compatible
- Authorization: Bearer only for openai / openai_compatible dialects and only when custom_http_key is non-empty
- Catches only network/timeout/HTTP/JSON errors (ProviderError or json.JSONDecodeError). Never catches AttributeError.
"""
from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from ..security import is_localhost
from .base import ProviderError
from .http_client import post_local_http

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    import sqlalchemy as sa

    from ..config import Settings
    from ..db import User


def answer_question(settings: Settings, engine: sa.Engine, user: User, question: str) -> tuple[str, bool]:
    """Ask the configured local model a free-form question.
    Returns (answer_text, model_available).
    """
    url = (settings.custom_http_url or "").strip()
    model = (settings.custom_http_model or "").strip()

    if not model:
        return (
            "No AI model is configured. Ask your admin to set CUSTOM_HTTP_URL and "
            "CUSTOM_HTTP_MODEL in the server .env file.",
            False,
        )

    if not is_localhost(url):
        return ("AI endpoint must be localhost", False)

    from ..search import search_similar_leads

    query_uid = None if getattr(user, "role", "") == "admin" else getattr(user, "id", None)
    try:
        leads = search_similar_leads(engine, question, query_uid, limit=3)
    except Exception as exc:
        log.warning("chat: semantic search failed: %s", exc)
        leads = []

    context = ""
    sources = []
    if leads:
        context = "Relevant leads for context:\n"
        for lead_item in leads:
            context += f"- Lead {lead_item['public_id']} ({lead_item['name']}): {lead_item['message']}\n"
            sources.append(lead_item["public_id"])
        context += "\n"

    prompt = context + f"User Question: {question}\nAnswer the question using the context above if relevant."

    dialect = settings.custom_http_dialect or "ollama"
    timeout = settings.model_timeout_s
    headers = {}

    if dialect in ("openai", "openai_compatible"):
        if settings.custom_http_key:
            headers["Authorization"] = f"Bearer {settings.custom_http_key}"
        payload = {"model": model, "messages": [{"role": "user", "content": prompt}]}
    elif dialect == "ollama":
        payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False}
    else:
        return (f"Unsupported dialect: {dialect}", False)

    try:
        raw = post_local_http(url, payload, timeout_s=timeout, headers=headers)
        data = json.loads(raw)
        if dialect == "ollama":
            text = data.get("message", {}).get("content") or data.get("response", "")
        else:
            text = data["choices"][0]["message"]["content"]
    except ProviderError as e:
        if e.kind == "refused":
            return ("AI endpoint must be localhost", False)
        if e.kind == "timeout":
            return ("The model did not respond in time. Please try again.", False)
        return ("Model error: Server failed to respond. Check server configuration.", False)
    except (json.JSONDecodeError, KeyError, IndexError) as e:
        return (f"Model error: {type(e).__name__}. Check server configuration.", False)

    if sources:
        text += f"\n\nSources: {', '.join(sources)}"
    return (text, True)
