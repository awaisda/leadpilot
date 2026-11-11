from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import sqlalchemy as sa

from leadpilot.ai.base import ProviderError
from leadpilot.ai.chat import _knowledge_context, answer_with_context
from leadpilot.ai.knowledge import search_project_knowledge
from leadpilot.config import Settings
from leadpilot.db import Lead, LeadScore, User, read_session, write_session

from .conftest import add_user, make_lead


def _settings(engine) -> Settings:
    return Settings(app_env="test", database_url=str(engine.url), custom_http_model="")


def _user_id(engine, email: str) -> int:
    with read_session(engine) as s:
        return int(s.scalar(sa.select(User.id).where(User.email == email)))


def _admin():
    return SimpleNamespace(id=1, role="admin")


def test_lead_detail_uses_current_database(engine):
    lid = make_lead(
        engine,
        phone="+923002220001",
        name="Live Detail Lead",
        label="hot",
        score=93,
        message="Need solar urgently.",
    )
    result = answer_with_context(_settings(engine), engine, _admin(), f"Show me details of lead L{lid}")
    assert result.intent == "lead_detail"
    assert result.used_model is False
    assert "Live Detail Lead" in result.text
    assert "Status: new" in result.text
    assert "hot 93" in result.text
    assert "No AI model is configured" not in result.text


def test_followup_reuses_the_last_unambiguous_lead(engine):
    lid = make_lead(engine, phone="+923002220002", name="Followup Lead", label="hot", score=92)
    with write_session(engine) as s:
        score = s.scalar(sa.select(LeadScore).where(LeadScore.lead_id == lid))
        score.factors = ["Intent: purchase (+25)", "Urgency: immediate (+20)"]

    first = answer_with_context(_settings(engine), engine, _admin(), f"Show me details of lead L{lid}")
    history = [
        {"role": "user", "content": f"Show me details of lead L{lid}"},
        {"role": "assistant", "content": first.text},
    ]
    second = answer_with_context(_settings(engine), engine, _admin(), "Why is it hot?", history)

    assert second.intent == "why"
    assert "Followup Lead" in second.text
    assert "Intent: purchase (+25)" in second.text
    assert "current hot threshold" in second.text.lower()


def test_list_history_with_many_ids_asks_for_clarification(engine):
    first = make_lead(engine, phone="+923002220011", name="First Lead")
    second = make_lead(engine, phone="+923002220012", name="Second Lead")
    with read_session(engine) as s:
        ids = [s.get(Lead, first).public_id, s.get(Lead, second).public_id]
    history = [
        {"role": "user", "content": "Which leads are hot?"},
        {"role": "assistant", "content": "\n".join(f"Lead {item}" for item in ids)},
    ]

    result = answer_with_context(_settings(engine), engine, _admin(), "Why is it hot?", history)

    assert result.intent == "need_reference"
    assert "Which lead" in result.text


def test_stats_answer_is_a_real_sql_count(engine):
    make_lead(engine, phone="+923002220021", label="hot", score=90)
    make_lead(engine, phone="+923002220022", label="hot", score=80)
    make_lead(engine, phone="+923002220023", label="warm", score=50)

    result = answer_with_context(_settings(engine), engine, _admin(), "How many hot leads?")

    assert result.intent == "stats"
    assert result.used_model is False
    assert "Matching leads: 2 (hot)" in result.text
    assert "hot 2" in result.text


def test_model_failure_question_retrieves_the_real_fallback_source():
    question = "What happens when the AI model fails?"
    hits = search_project_knowledge(question, limit=5)
    context = _knowledge_context(hits, question)

    assert any(hit["path"] == "leadpilot/jobs/worker.py" for hit in hits)
    assert "max attempts reached; rules extractor used" in context


def test_project_question_returns_verified_source_without_model(engine):
    result = answer_with_context(
        _settings(engine), engine, _admin(), "Which module handles duplicate detection?"
    )

    assert result.intent == "knowledge"
    assert result.used_model is False
    assert any("leadpilot/leads/service.py" in item for item in result.sources)
    assert "No AI model is configured" in result.text
    assert "service.py" in result.text


def test_project_question_passes_source_context_to_model(engine):
    settings = Settings(
        app_env="test",
        database_url=str(engine.url),
        custom_http_model="test-model",
        custom_http_dialect="ollama",
        custom_http_url="http://127.0.0.1:11434/api/chat",
    )
    with patch("leadpilot.ai.chat.post_local_http") as mock_post:
        mock_post.return_value = b'{"message": {"content": "Duplicate detection uses the phone index."}}'
        result = answer_with_context(
            settings, engine, _admin(), "Which module handles duplicate detection?"
        )

    assert result.used_model is True
    assert result.model_available is True
    assert any("service.py" in item for item in result.sources)
    prompt = mock_post.call_args.args[1]["messages"][-1]["content"]
    assert "VERIFIED CONTEXT" in prompt
    assert "leadpilot/leads/service.py" in prompt


def test_model_failure_falls_back_to_source_excerpts(engine):
    settings = Settings(
        app_env="test",
        database_url=str(engine.url),
        custom_http_model="test-model",
        custom_http_dialect="ollama",
        custom_http_url="http://127.0.0.1:11434/api/chat",
    )
    with patch(
        "leadpilot.ai.chat.post_local_http",
        side_effect=ProviderError("timeout", "deadline"),
    ):
        result = answer_with_context(
            settings, engine, _admin(), "Which module handles duplicate detection?"
        )

    assert result.used_model is False
    assert result.error_code == "model_timeout"
    assert "did not respond" in result.text
    assert "service.py" in result.text


def test_action_request_is_refused_and_does_not_write(engine):
    lid = make_lead(engine, phone="+923002220031", name="Protected Lead", status="new")
    with read_session(engine) as s:
        before_status = s.get(Lead, lid).status

    result = answer_with_context(_settings(engine), engine, _admin(), f"Delete lead L{lid}")

    with read_session(engine) as s:
        after_status = s.get(Lead, lid).status
    assert result.intent == "action_refused"
    assert "cannot change leads" in result.text
    assert before_status == after_status == "new"


def test_cross_user_lookup_allows_reading_record(engine):
    add_user(engine, email="owner_x@x.test", role="user")
    add_user(engine, email="owner_y@x.test", role="user")
    owner = _user_id(engine, "owner_x@x.test")
    other = _user_id(engine, "owner_y@x.test")
    lid = make_lead(engine, phone="+923002220041", name="Secret Owner Lead", owner_id=owner)

    result = answer_with_context(
        _settings(engine),
        engine,
        SimpleNamespace(id=other, role="user"),
        f"Show me details of lead L{lid}",
    )

    assert "Secret Owner Lead" in result.text


def test_missing_lead_is_reported_not_invented(engine):
    result = answer_with_context(_settings(engine), engine, _admin(), "Show me details of lead L999999")
    assert result.intent == "lead_detail"
    assert "No matching lead" in result.text
    assert "Lead L999999" not in result.text.split("No matching lead")[0]
