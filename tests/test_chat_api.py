from __future__ import annotations

import re

import sqlalchemy as sa

from leadpilot.app import create_app
from leadpilot.db import Activity, ChatMessage, Lead, User, read_session

from .conftest import add_user, login, make_lead


def test_api_requires_authentication_without_redirect(client):
    response = client.post("/api/chat", json={"question": "hello"})
    assert response.status_code == 401
    assert response.is_json
    assert response.get_json()["code"] == "auth_required"


def test_api_rejects_empty_question(client, engine):
    add_user(engine, email="chat_api_empty@x.test", role="user")
    assert login(client, "chat_api_empty@x.test", "correct-horse-1").status_code == 302

    response = client.post("/api/chat", json={"question": "   "})
    wrong_type = client.post("/api/chat", json={"question": 123})

    assert response.status_code == 400
    assert response.get_json()["error_code"] == "empty_question"
    assert wrong_type.status_code == 400
    assert wrong_type.get_json()["error_code"] == "invalid_question"


def test_api_returns_json_lead_answer_and_saves_history(client, engine):
    add_user(engine, email="chat_api_user@x.test", role="user")
    assert login(client, "chat_api_user@x.test", "correct-horse-1").status_code == 302
    with read_session(engine) as s:
        uid = int(s.scalar(sa.select(User.id).where(User.email == "chat_api_user@x.test")))
    lid = make_lead(engine, phone="+923003330001", name="API Chat Lead", label="hot", score=88, owner_id=uid)

    response = client.post("/api/chat", json={"question": f"Show me details of lead L{lid}"})

    assert response.status_code == 200
    assert "Location" not in response.headers
    data = response.get_json()
    assert data["ok"] is True
    assert "API Chat Lead" in data["answer"]
    assert data["meta"]["source"] == "live_database"
    assert data["meta"]["used_model"] is False
    with read_session(engine) as s:
        rows = s.scalars(
            sa.select(ChatMessage).order_by(ChatMessage.id.asc())
        ).all()
        lead = s.get(Lead, lid)
    assert [row.role for row in rows] == ["user", "assistant"]
    assert rows[0].content.startswith("Show me details")
    assert rows[1].content == data["answer"]
    assert lead.status == "new"


def test_api_followup_uses_saved_conversation_context(client, engine):
    add_user(engine, email="chat_api_follow@x.test", role="user")
    assert login(client, "chat_api_follow@x.test", "correct-horse-1").status_code == 302
    with read_session(engine) as s:
        uid = int(s.scalar(sa.select(User.id).where(User.email == "chat_api_follow@x.test")))
    lid = make_lead(engine, phone="+923003330002", name="Follow API Lead", label="hot", score=91, owner_id=uid)

    first = client.post("/api/chat", json={"question": f"Show me details of lead L{lid}"})
    second = client.post("/api/chat", json={"question": "Why is it hot?"})

    assert first.status_code == second.status_code == 200
    assert "Follow API Lead" in second.get_json()["answer"]
    assert "hot threshold" in second.get_json()["answer"].lower()


def test_api_csrf_header_is_required_and_accepted(settings, engine):
    add_user(engine, email="chat_api_csrf@x.test", role="user")
    app = create_app(settings, csrf_enabled=True, engine=engine)
    client = app.test_client()

    page = client.get("/login")
    match = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
    assert match
    assert client.post(
        "/login",
        data={
            "email": "chat_api_csrf@x.test",
            "password": "correct-horse-1",
            "csrf_token": match.group(1).decode(),
        },
    ).status_code == 302

    chat_page = client.get("/chat")
    token = re.search(rb'name="csrf_token" value="([^"]+)"', chat_page.data)
    assert token
    accepted = client.post(
        "/api/chat",
        json={"question": "How many leads are there?"},
        headers={"X-CSRFToken": token.group(1).decode()},
    )
    rejected = client.post("/api/chat", json={"question": "How many leads are there?"})

    assert accepted.status_code == 200
    assert accepted.is_json
    assert rejected.status_code == 400
    assert rejected.get_json()["code"] == "csrf_failed"


def test_api_allows_viewing_another_users_lead(client, engine):
    add_user(engine, email="chat_api_owner@x.test", role="user")
    add_user(engine, email="chat_api_other@x.test", role="user")
    with read_session(engine) as s:
        owner_id = int(s.scalar(
            sa.select(User.id).where(User.email == "chat_api_owner@x.test")
        ))
    lid = make_lead(engine, phone="+923003330003", name="Other User Secret", owner_id=owner_id)
    assert login(client, "chat_api_other@x.test", "correct-horse-1").status_code == 302

    response = client.post("/api/chat", json={"question": f"Show me details of lead L{lid}"})

    assert response.status_code == 200
    assert "Other User Secret" in response.get_json()["answer"]


def test_api_does_not_execute_actions(client, engine):
    add_user(engine, email="chat_api_action@x.test", role="user")
    assert login(client, "chat_api_action@x.test", "correct-horse-1").status_code == 302
    with read_session(engine) as s:
        uid = int(s.scalar(sa.select(User.id).where(User.email == "chat_api_action@x.test")))
    lid = make_lead(
        engine, phone="+923003330004", name="Action Guard Lead", status="new", owner_id=uid
    )
    with read_session(engine) as s:
        before = s.get(Lead, lid).status
        before_activity = s.scalar(
            sa.select(sa.func.count()).select_from(Activity).where(Activity.lead_id == lid)
        )

    response = client.post("/api/chat", json={"question": f"Delete lead L{lid}"})

    assert response.status_code == 200
    assert "cannot change leads" in response.get_json()["answer"]
    with read_session(engine) as s:
        after = s.get(Lead, lid).status
        after_activity = s.scalar(
            sa.select(sa.func.count()).select_from(Activity).where(Activity.lead_id == lid)
        )
    assert before == after == "new"
    assert before_activity == after_activity
