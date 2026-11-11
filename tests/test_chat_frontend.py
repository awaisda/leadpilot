from __future__ import annotations

from pathlib import Path

from .conftest import add_user, login

ROOT = Path(__file__).resolve().parent.parent


def test_chat_page_exposes_async_form_contract(client, engine):
    add_user(engine, email="chat_ui@x.test", role="user")
    assert login(client, "chat_ui@x.test", "correct-horse-1").status_code == 302

    response = client.get("/chat")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'data-chat-form' in html
    assert 'data-endpoint="/api/chat"' in html
    assert '<textarea id="question"' in html
    assert 'id="chat-status"' in html
    assert 'role="log"' in html
    assert 'style=' not in html


def test_chat_javascript_prevents_navigation_and_renders_safely():
    script = (ROOT / "leadpilot" / "web" / "static" / "app.js").read_text(encoding="utf-8")

    assert "event.preventDefault()" in script
    assert "fetch(form.dataset.endpoint" in script
    assert "X-CSRFToken" in script
    assert "AbortController" in script
    assert "event.isComposing" in script
    assert "!event.shiftKey" in script
    assert "requestSubmit" in script
    assert "submit.disabled = pending" in script
    assert "textContent" in script
    assert "innerHTML" not in script
    assert "window.location" not in script


def test_chat_page_has_no_inline_scripts():
    template = (ROOT / "leadpilot" / "web" / "templates" / "chat.html").read_text(encoding="utf-8")
    assert "<script" not in template.lower()
    assert "onclick=" not in template.lower()
    assert "style=" not in template.lower()
