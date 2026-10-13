from unittest.mock import patch

import pytest

from leadpilot.ai.chat import answer_question
from leadpilot.config import Settings


class DummyUser:
    id = 1
    role = "user"


@pytest.fixture
def dummy_user():
    u = DummyUser()
    return u


def test_ollama_dialect_no_authorization_header(engine, model_server, dummy_user):
    s = Settings(
        app_env="test",
        database_url=str(engine.url),
        custom_http_url=model_server.url,
        custom_http_dialect="ollama",
        custom_http_model="test-model",
        custom_http_key="should-not-be-sent",
        model_timeout_s=2.0,
    )
    with patch("leadpilot.ai.chat.post_local_http") as mock_post:
        mock_post.return_value = b'{"message": {"content": "Ollama answer"}}'
        ans, ok = answer_question(s, engine, dummy_user, "What is solar?")
        assert ok is True
        assert "Ollama answer" in ans
        assert mock_post.called
        headers_sent = mock_post.call_args.kwargs.get("headers", {})
        assert "Authorization" not in headers_sent


def test_openai_with_key_sends_authorization_bearer(engine, model_server, dummy_user):
    s = Settings(
        app_env="test",
        database_url=str(engine.url),
        custom_http_url=model_server.url,
        custom_http_dialect="openai",
        custom_http_model="gpt-4o",
        custom_http_key="sk-secret-key-123",
        model_timeout_s=2.0,
    )
    with patch("leadpilot.ai.chat.post_local_http") as mock_post:
        mock_post.return_value = b'{"choices": [{"message": {"content": "OpenAI answer"}}]}'
        ans, ok = answer_question(s, engine, dummy_user, "How many panels?")
        assert ok is True
        assert "OpenAI answer" in ans
        headers_sent = mock_post.call_args.kwargs.get("headers", {})
        assert headers_sent.get("Authorization") == "Bearer sk-secret-key-123"


def test_openai_without_key_no_header_no_error(engine, model_server, dummy_user):
    s = Settings(
        app_env="test",
        database_url=str(engine.url),
        custom_http_url=model_server.url,
        custom_http_dialect="openai",
        custom_http_model="local-openai",
        custom_http_key="",
        model_timeout_s=2.0,
    )
    with patch("leadpilot.ai.chat.post_local_http") as mock_post:
        mock_post.return_value = b'{"choices": [{"message": {"content": "Local answer"}}]}'
        ans, ok = answer_question(s, engine, dummy_user, "Cost estimate?")
        assert ok is True
        assert "Local answer" in ans
        headers_sent = mock_post.call_args.kwargs.get("headers", {})
        assert "Authorization" not in headers_sent


def test_server_500_handled_with_user_visible_message(engine, model_server, dummy_user):
    s = Settings(
        app_env="test",
        database_url=str(engine.url),
        custom_http_url=model_server.url,
        custom_http_dialect="ollama",
        custom_http_model="test-model",
        model_timeout_s=1.0,
    )
    model_server.mode = "500"
    ans, ok = answer_question(s, engine, dummy_user, "Hello?")
    assert ok is False
    assert "Model error: Server failed to respond" in ans


def test_chat_handles_search_failure_gracefully(engine, model_server, dummy_user):
    s = Settings(
        app_env="test",
        database_url=str(engine.url),
        custom_http_url=model_server.url,
        custom_http_dialect="ollama",
        custom_http_model="test-model",
        model_timeout_s=2.0,
    )
    with patch("leadpilot.search.search_similar_leads", side_effect=RuntimeError("search failed")):
        with patch("leadpilot.ai.chat.post_local_http") as mock_post:
            mock_post.return_value = b'{"message": {"content": "Answer despite search failure"}}'
            ans, ok = answer_question(s, engine, dummy_user, "How much?")
            assert ok is True
            assert "Answer despite search failure" in ans

