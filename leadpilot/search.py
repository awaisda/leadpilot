"""Pluggable embedding backend + semantic search for LeadPilot.

LEADPILOT_EMBEDDER env var (or config) controls which backend is tried:
  api                 – call the configured custom_http provider's embeddings endpoint
  fastembed           – fastembed (ONNX, no torch)
  sentence-transformers – SentenceTransformer (requires torch)
  none                – feature disabled

Auto-pick: tries each in order until one loads. If none loads the feature is
disabled (all functions no-op) and a WARNING is logged once.

The embedding dimension is fixed at 384 (all-MiniLM-L6-v2 compatible).
Fake test vectors from _fake_embed() also have this dimension.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import struct
from collections.abc import Callable
from datetime import UTC, datetime

import sqlalchemy as sa

from .db import Lead, read_session, write_session

log = logging.getLogger(__name__)

EMBED_DIM = 384  # fixed for all backends and fake embedder

# ---------------------------------------------------------------------------
# Backend resolution
# ---------------------------------------------------------------------------

EmbedFn = Callable[[str], list[float]]

_embed_fn: EmbedFn | None = None  # set once at import time
_embedder_name: str = "none"


def _fake_embed(text: str) -> list[float]:
    """Deterministic hash-based unit-vector of EMBED_DIM floats.
    Produces the same output for the same input. Used in tests."""
    digest = hashlib.sha256(text.encode()).digest()
    # Repeat digest to fill 384 floats (4 bytes each)
    needed = EMBED_DIM * 4
    raw = (digest * (needed // len(digest) + 1))[:needed]
    floats = list(struct.unpack(f"{EMBED_DIM}f", raw))
    # Normalise to unit vector
    mag = sum(x * x for x in floats) ** 0.5 or 1.0
    return [x / mag for x in floats]


def _try_fastembed() -> EmbedFn | None:
    try:
        from fastembed import TextEmbedding  # type: ignore
        log.info("search: loading fastembed model (ONNX, no torch)…")
        _m = TextEmbedding("BAAI/bge-small-en-v1.5")
        def _fn(text: str) -> list[float]:
            vec = next(iter(_m.embed([text])))
            return [float(x) for x in vec]
        return _fn
    except Exception as exc:
        log.debug("search: fastembed not available: %s", exc)
        return None


def _try_sentence_transformers() -> EmbedFn | None:
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore
        log.info("search: loading sentence-transformers model. "
                 "May download a large model if not cached…")
        _m = SentenceTransformer("all-MiniLM-L6-v2")
        def _fn(text: str) -> list[float]:
            return _m.encode([text])[0].tolist()
        return _fn
    except Exception as exc:
        log.debug("search: sentence-transformers not available: %s", exc)
        return None


def _try_api(settings) -> EmbedFn | None:
    """Use the configured LLM provider's embeddings endpoint (OpenAI-compatible)."""
    if settings is None:
        return None
    url = (settings.custom_http_url or "").strip()
    model = (settings.custom_http_model or "").strip()
    if not url or not model:
        return None
    # Convert chat URL → embeddings URL (OpenAI convention)
    emb_url = url.replace("/chat/completions", "/embeddings").replace("/api/chat", "/api/embeddings")
    try:
        import httpx
        r = httpx.post(emb_url, json={"model": model, "input": ["test"]}, timeout=5)
        if r.status_code >= 400:
            return None
        log.info("search: using API embeddings endpoint %s", emb_url)
        def _fn(text: str) -> list[float]:
            resp = httpx.post(emb_url, json={"model": model, "input": [text]}, timeout=10)
            resp.raise_for_status()
            return resp.json()["data"][0]["embedding"]
        return _fn
    except Exception as exc:
        log.debug("search: API embeddings not available: %s", exc)
        return None


def _resolve_embedder(preference: str, settings=None) -> tuple[str, EmbedFn | None]:
    """Try backends in preference order. Returns (name, fn_or_None)."""
    order = [p.strip() for p in preference.split(",")]
    for name in order:
        if name == "none":
            return "none", None
        if name == "fake":
            return "fake", _fake_embed
        if name == "fastembed":
            fn = _try_fastembed()
            if fn:
                return "fastembed", fn
        elif name == "sentence-transformers":
            fn = _try_sentence_transformers()
            if fn:
                return "sentence-transformers", fn
        elif name == "api":
            fn = _try_api(settings)
            if fn:
                return "api", fn
    return "none", None


def _init_embedder(settings=None) -> None:
    global _embed_fn, _embedder_name
    preference = os.getenv("LEADPILOT_EMBEDDER", "fastembed,sentence-transformers,api")
    _embedder_name, _embed_fn = _resolve_embedder(preference, settings)
    if _embed_fn is None:
        log.warning(
            "search: no embedder loaded (tried %s). "
            "Semantic search disabled. Set LEADPILOT_EMBEDDER=none to silence this.",
            preference,
        )
    else:
        log.info("search: active embedder = %s", _embedder_name)


# Initialise at import time with no settings (settings-less init is fine for
# fastembed/sentence-transformers; api backend requires settings to be passed
# explicitly by the app).
_init_embedder()


def reinit_embedder(settings=None) -> None:
    """Call from app factory to re-resolve with full settings (for 'api' backend)."""
    _init_embedder(settings)


def active_embedder_name() -> str:
    return _embedder_name


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def utcnow() -> datetime:
    return datetime.now(UTC)


def is_search_enabled(engine: sa.Engine) -> bool:
    """True iff an embedder is active AND sqlite-vec is loaded on this engine."""
    if _embed_fn is None:
        return False
    try:
        with read_session(engine) as s:
            s.execute(sa.text("SELECT vec_version()")).scalar()
            return True
    except sa.exc.OperationalError:
        return False


def embed_text(text: str) -> list[float]:
    """Embed text using the active backend. Raises RuntimeError if none active."""
    if _embed_fn is None:
        raise RuntimeError("No embedder is active. Set LEADPILOT_EMBEDDER.")
    raw = _embed_fn(text)
    if hasattr(raw, "tolist"):
        raw = raw.tolist()
    return [float(x) for x in raw]


def index_lead(engine: sa.Engine, lead_id: int) -> None:
    """Create or replace the embedding for a lead (idempotent)."""
    if not is_search_enabled(engine):
        return

    with read_session(engine) as s:
        lead = s.scalar(sa.select(Lead).where(Lead.id == lead_id))
        if not lead:
            return
        parts = [f"Name: {lead.name}"]
        if lead.city:
            parts.append(f"City: {lead.city}")
        if lead.property_type:
            parts.append(f"Property: {lead.property_type}")
        parts.append(f"Message: {lead.message}")
        doc = "\n".join(parts)
        owner_id = lead.owner_id

    embedding = embed_text(doc)
    emb_json = json.dumps([float(x) for x in embedding])

    with write_session(engine) as s:
        s.execute(sa.text("DELETE FROM lead_embeddings WHERE lead_id = :lid"), {"lid": lead_id})
        s.execute(
            sa.text(
                "INSERT INTO lead_embeddings (lead_id, owner_id, embedding, updated_at)"
                " VALUES (:lid, :oid, :emb, :dt)"
            ),
            {"lid": lead_id, "oid": owner_id, "emb": emb_json, "dt": utcnow().isoformat()},
        )


def remove_lead_index(engine: sa.Engine, lead_id: int) -> None:
    if not is_search_enabled(engine):
        return
    with write_session(engine) as s:
        s.execute(sa.text("DELETE FROM lead_embeddings WHERE lead_id = :lid"), {"lid": lead_id})


def search_similar_leads(
    engine: sa.Engine,
    text: str,
    owner_id: int | None,
    limit: int = 5,
) -> list[dict]:
    """Return up to `limit` leads semantically similar to `text`.

    Security contract
    -----------------
    owner_id=None   → admin: all leads including NULL-owner are eligible.
    owner_id=<int>  → normal user: only leads with owner_id matching are
                      returned; NULL-owner leads are never returned.

    Starvation protection
    ---------------------
    sqlite-vec's vec0 does not support owner predicates inside the MATCH
    clause.  We fetch a widening candidate window from the index until we
    have collected `limit` owner-matching rows, or until a cap is reached.
    """
    if not is_search_enabled(engine) or not text.strip():
        return []

    emb = embed_text(text)
    emb_json = json.dumps([float(x) for x in emb])

    # Widening-window KNN: start at limit*4, double up to a hard cap.
    # This handles the starvation case where many other-owner leads rank
    # higher than the target user's leads.
    CAP = 500
    k = min(limit * 4, CAP)
    owner_matches: list = []

    while True:
        with read_session(engine) as s:
            rows = s.execute(
                sa.text(
                    "SELECT lead_id, owner_id AS emb_owner, distance"
                    " FROM lead_embeddings"
                    " WHERE embedding MATCH :emb AND k = :k"
                    " ORDER BY distance"
                ),
                {"emb": emb_json, "k": k},
            ).mappings().all()

        # Apply owner filter in Python (security boundary)
        if owner_id is None:
            # Admin: accept all, including NULL-owner
            owner_matches = list(rows)
        else:
            owner_matches = [r for r in rows if r["emb_owner"] == owner_id]

        enough = len(owner_matches) >= limit
        exhausted = len(rows) < k  # vec0 returned fewer than we asked for
        at_cap = k >= CAP

        if enough or exhausted or at_cap:
            break
        k = min(k * 2, CAP)

    owner_matches = owner_matches[:limit]
    if not owner_matches:
        return []

    ids = [r["lead_id"] for r in owner_matches]
    dist_map = {r["lead_id"]: r["distance"] for r in owner_matches}

    # Defense-in-depth: re-fetch leads from the SQL side with the owner
    # predicate applied in SQL too, so even a bug in the Python filter
    # can't leak cross-owner data.
    sql_cond = [Lead.id.in_(ids)]
    if owner_id is not None:
        sql_cond.append(Lead.owner_id == owner_id)
        sql_cond.append(Lead.owner_id.isnot(None))

    with read_session(engine) as s:
        db_rows = s.scalars(sa.select(Lead).where(*sql_cond)).all()

    result = [
        {
            "id": row.id,
            "public_id": row.public_id,
            "name": row.name,
            "city": row.city,
            "message": row.message,
            "status": row.status,
            "owner_id": row.owner_id,
            "distance": dist_map.get(row.id),
        }
        for row in db_rows
    ]
    result.sort(key=lambda x: x["distance"] or 0)
    return result
