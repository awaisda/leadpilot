from __future__ import annotations

import os
from pathlib import Path

from leadpilot.ai import knowledge


def test_index_returns_relevant_verified_source():
    hits = knowledge.search_project_knowledge("how is a lead scored", limit=4)
    assert hits
    paths = [hit["path"] for hit in hits]
    assert any(path == "leadpilot/scoring/engine.py" for path in paths)
    assert all(hit["start_line"] >= 1 for hit in hits)
    assert all(hit["text"] for hit in hits)


def test_duplicate_detection_question_prefers_source_module():
    hits = knowledge.search_project_knowledge("which module handles duplicate detection", limit=3)
    assert hits
    assert hits[0]["path"] == "leadpilot/leads/service.py"


def test_index_never_returns_known_secret_defaults():
    for question in ("secret key config", "hmac token password", "api key settings"):
        rendered = "\n".join(hit["text"] for hit in knowledge.search_project_knowledge(question, limit=5))
        assert "dev-secret-change-me" not in rendered
        assert "dev-hmac-secret" not in rendered
        assert "dev-internal-token" not in rendered


def test_index_rebuilds_when_file_changes(tmp_path: Path, monkeypatch):
    note = tmp_path / "note.md"
    note.write_text("# Notes\n\nalpha marker lives here.\n", encoding="utf-8")
    monkeypatch.setattr(knowledge, "ROOT", tmp_path)
    monkeypatch.setattr(knowledge, "ALLOWED_FILES", ("note.md",))

    first = knowledge.search_project_knowledge("alpha marker", limit=2)
    assert first and "alpha marker" in first[0]["text"]

    note.write_text("# Notes\n\nbeta marker replaced it.\n", encoding="utf-8")
    stat = note.stat()
    os.utime(note, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    second = knowledge.search_project_knowledge("beta marker", limit=2)
    assert second and "beta marker" in second[0]["text"]


def test_index_redacts_sensitive_file_values(tmp_path: Path, monkeypatch):
    note = tmp_path / "config.md"
    note.write_text(
        '# Config\n\nsecret_key = "dev-secret-change-me"\napi_key = "sk-live-should-not-leak"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(knowledge, "ROOT", tmp_path)
    monkeypatch.setattr(knowledge, "ALLOWED_FILES", ("config.md",))

    hits = knowledge.search_project_knowledge("secret key config", limit=2)
    rendered = "\n".join(hit["text"] for hit in hits)
    assert "dev-secret-change-me" not in rendered
    assert "sk-live-should-not-leak" not in rendered
