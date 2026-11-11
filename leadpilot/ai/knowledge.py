"""Lightweight, self-hosted retrieval over verified LeadPilot docs and source.

No vector database and no network calls. The index is rebuilt automatically when
an allow-listed file's mtime or size changes, so answers do not get stuck on
stale documentation. Secrets and environment files are never indexed.
"""
from __future__ import annotations

import math
import re
import threading
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ALLOWED_FILES = (
    "README.md",
    "docs/MODEL.md",
    "docs/DECISIONS.md",
    "docs/overhaul/ARCHITECTURE.md",
    "docs/overhaul/FINAL_REPORT.md",
    "docs/overhaul/ML_REPORT.md",
    "docs/overhaul/MODEL_CARD.md",
    "docs/overhaul/UI_GUIDE.md",
    "docs/overhaul/DECISIONS.md",
    "docs/overhaul/PROGRESS.md",
    "docs/overhaul/CHATBOT.md",
    "leadpilot/app.py",
    "leadpilot/config.py",
    "leadpilot/db.py",
    "leadpilot/phone.py",
    "leadpilot/schemas.py",
    "leadpilot/search.py",
    "leadpilot/security.py",
    "leadpilot/ai/ensemble.py",
    "leadpilot/ai/chain.py",
    "leadpilot/ai/fallback.py",
    "leadpilot/ai/cues.py",
    "leadpilot/ai/http_client.py",
    "leadpilot/scoring/engine.py",
    "leadpilot/scoring/model.py",
    "leadpilot/scoring/features.py",
    "leadpilot/leads/service.py",
    "leadpilot/leads/state.py",
    "leadpilot/jobs/queue.py",
    "leadpilot/jobs/worker.py",
    "leadpilot/internal/routes.py",
    "leadpilot/web/routes.py",
    "leadpilot/web/templates/chat.html",
    "leadpilot/web/templates/lead.html",
    "leadpilot/web/templates/base.html",
    "leadpilot/web/static/app.js",
)

_WINDOW = 30
_OVERLAP = 6
_MAX_CHUNK = 1400
_SECRET_LITERALS = (
    "dev-secret-change-me",
    "dev-hmac-secret",
    "dev-internal-token",
    "change-me-long-random",
)
_SENSITIVE = re.compile(
    r"(?i)\b(secret|password|passwd|api[_-]?key|token|hmac|encryption[_-]?key)\b"
)
_QUOTED = re.compile(r"(['\"])(?:(?!\1).)*\1")
_SECRET_TOKEN = re.compile(r"\b(?:sk|pk)-[A-Za-z0-9_-]{8,}\b")
_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for", "from",
    "how", "i", "in", "is", "it", "its", "of", "on", "or", "that", "the", "this",
    "to", "was", "what", "when", "where", "which", "who", "why", "with", "you",
    "me", "my", "our", "we", "can", "could", "should", "would", "will", "please",
    "show", "tell", "give", "about", "into", "using", "use", "leadpilot",
}
_SYNONYMS = {
    "score": ("scoring", "scored", "points", "label", "hot", "warm", "cold"),
    "scored": ("score", "scoring", "points", "label"),
    "scoring": ("score", "scored", "points", "engine"),
    "hot": ("warm", "cold", "label", "threshold"),
    "label": ("hot", "warm", "cold", "threshold"),
    "chat": ("chatbot", "assistant", "ask", "ai"),
    "chatbot": ("chat", "assistant", "ask"),
    "duplicate": ("dedup", "duplicates", "phone", "unique"),
    "dup": ("dedup", "duplicate", "unique"),
    "worker": ("job", "queue", "analysis", "lease"),
    "queue": ("job", "worker", "queued"),
    "automation": ("n8n", "webhook", "outbox", "workflow"),
    "webhook": ("outbox", "n8n", "automation"),
    "route": ("routes", "endpoint", "blueprint", "url"),
    "database": ("schema", "sqlite", "table", "model"),
    "schema": ("table", "database", "migration"),
    "intake": ("submit", "lead", "phone", "duplicate"),
    "ai": ("model", "extractor", "ml", "worker", "ollama"),
    "model": ("ml", "extractor", "scoring", "ollama", "fallback", "error"),
    "failure": ("error", "fallback", "failed", "retry"),
    "fails": ("fallback", "error", "failure", "retry", "unavailable", "attempts", "rules", "failing"),
    "failed": ("fallback", "error", "failure", "retry", "failing"),
    "failing": ("fallback", "error", "failure", "retry", "attempts", "rules"),
    "enter": ("intake", "submit", "submitted", "created", "received"),
    "new": ("intake", "created", "submit", "received"),
    "system": ("architecture", "flow", "pipeline"),
}
_TOKEN = re.compile(r"[a-zA-Z0-9_]+")


@dataclass(frozen=True)
class _Chunk:
    path: str
    start: int
    end: int
    text: str
    tokens: Counter
    length: int


@dataclass(frozen=True)
class _Index:
    chunks: tuple[_Chunk, ...]
    avg_len: float
    idf: dict[str, float]
    built_at: float
    files: tuple[str, ...]


_LOCK = threading.Lock()
_INDEX: _Index | None = None
_INDEX_KEY: tuple | None = None


def _redact(text: str) -> str:
    for literal in _SECRET_LITERALS:
        text = text.replace(literal, "***")
    text = _SECRET_TOKEN.sub("***", text)
    out = []
    for line in text.splitlines():
        if _SENSITIVE.search(line):
            line = _QUOTED.sub('"***"', line)
        out.append(line)
    return "\n".join(out)


def _tokens(text: str) -> list[str]:
    return [
        token.lower()
        for token in _TOKEN.findall(text)
        if len(token) >= 2 and token.lower() not in _STOP
    ]


def _chunks_for(path: str, text: str) -> list[_Chunk]:
    lines = text.splitlines()
    if not lines:
        return []
    chunks: list[_Chunk] = []
    step = max(1, _WINDOW - _OVERLAP)
    for start in range(0, len(lines), step):
        block = lines[start:start + _WINDOW]
        if not block:
            break
        body = "\n".join(block)
        if not body.strip():
            continue
        if len(body) > _MAX_CHUNK:
            body = body[:_MAX_CHUNK]
        tokens = Counter(_tokens(body))
        chunks.append(
            _Chunk(
                path=path,
                start=start + 1,
                end=start + len(block),
                text=body,
                tokens=tokens,
                length=max(1, sum(tokens.values())),
            )
        )
    return chunks


def _file_key() -> tuple:
    key = []
    for rel in ALLOWED_FILES:
        path = ROOT / rel
        try:
            stat = path.stat()
        except OSError:
            continue
        key.append((rel, stat.st_mtime_ns, stat.st_size))
    return tuple(key)


def _build() -> _Index:
    chunks: list[_Chunk] = []
    used: list[str] = []
    for rel in ALLOWED_FILES:
        path = ROOT / rel
        try:
            raw = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        text = _redact(raw)
        if not text.strip():
            continue
        used.append(rel)
        chunks.extend(_chunks_for(rel, text))
    df: Counter = Counter()
    for chunk in chunks:
        df.update(set(chunk.tokens))
    n = max(1, len(chunks))
    idf = {term: math.log((n - count + 0.5) / (count + 0.5) + 1.0) for term, count in df.items()}
    avg_len = sum(chunk.length for chunk in chunks) / n if chunks else 1.0
    return _Index(
        chunks=tuple(chunks),
        avg_len=avg_len,
        idf=idf,
        built_at=__import__("time").time(),
        files=tuple(used),
    )


def _index() -> _Index:
    global _INDEX, _INDEX_KEY
    current = _file_key()
    with _LOCK:
        if _INDEX is None or current != _INDEX_KEY:
            _INDEX = _build()
            _INDEX_KEY = current
        return _INDEX


def index_info() -> dict:
    idx = _index()
    return {"files": len(idx.files), "chunks": len(idx.chunks), "built_at": idx.built_at}


def search_project_knowledge(query: str, limit: int = 4) -> list[dict]:
    """Return BM25-ranked source/doc excerpts with path and line metadata."""
    query = (query or "").strip()[:300]
    if not query:
        return []
    terms = _tokens(query)
    if not terms:
        return []
    expanded = []
    for term in terms:
        expanded.append(term)
        expanded.extend(_SYNONYMS.get(term, ()))
    query_terms = list(dict.fromkeys(expanded))
    idx = _index()
    if not idx.chunks:
        return []

    k1, b = 1.4, 0.75
    phrase = " ".join(query.lower().split())
    implementation_question = bool(
        re.search(r"\b(module|file|route|function|class|schema|implementation|source)\b", query, re.I)
    )
    scored: list[tuple[float, _Chunk]] = []
    for chunk in idx.chunks:
        score = 0.0
        path_tokens = set(_tokens(chunk.path.replace("/", " ").replace(".", " ")))
        for term in query_terms:
            tf = chunk.tokens.get(term, 0)
            if term in path_tokens:
                score += 3.0 * idx.idf.get(term, 0.0)
            if not tf:
                continue
            denom = tf + k1 * (1 - b + b * chunk.length / idx.avg_len)
            score += idx.idf.get(term, 0.0) * (tf * (k1 + 1) / denom)
        if phrase and phrase in " ".join(chunk.text.lower().split()):
            score += 2.5
        if implementation_question and chunk.path.endswith(".py"):
            score *= 1.3
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda item: (-item[0], item[1].path, item[1].start))

    out = []
    for score, chunk in scored[: max(1, min(int(limit or 4), 6))]:
        out.append(
            {
                "path": chunk.path,
                "start_line": chunk.start,
                "end_line": chunk.end,
                "score": round(score, 3),
                "text": chunk.text.strip(),
            }
        )
    return out
