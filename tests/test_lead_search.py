"""Search and intake-isolation regression tests (verified defects 2.3 / 2.2)."""
from __future__ import annotations

import sqlalchemy as sa

from leadpilot.db import Activity, Lead, User, read_session

from .conftest import add_user, make_lead


def test_full_phone_search_in_any_format(admin_client, engine):
    make_lead(engine, phone="+923001234567", name="Phone Search Target")
    for query in ("03001234567", "+923001234567", "00923001234567", "0300 1234567"):
        r = admin_client.get("/leads", query_string={"q": query})
        assert r.status_code == 200
        assert "Phone Search Target" in r.get_data(as_text=True), query


def test_message_text_search(admin_client, engine):
    make_lead(engine, name="Message Search Target", message="mujhe rooftop solar system chahiye Lahore")
    r = admin_client.get("/leads", query_string={"q": "rooftop solar"})
    assert "Message Search Target" in r.get_data(as_text=True)


def test_urdu_message_search(admin_client, engine):
    make_lead(engine, name="Urdu Search Target", message="گھر کے لیے سولر چاہیے")
    r = admin_client.get("/leads", query_string={"q": "سولر"})
    assert "Urdu Search Target" in r.get_data(as_text=True)


def test_duplicate_from_another_owner_does_not_leak(admin_client, engine):
    add_user(engine, email="owner@x.test", role="user", name="Owner")
    with read_session(engine) as s:
        owner_id = s.scalar(sa.select(User.id).where(User.email == "owner@x.test"))
    lead_id = make_lead(engine, phone="+923009998877", name="Other Owner Lead", owner_id=owner_id)

    r = admin_client.post("/api/leads", json={
        "name": "Anonymous", "phone": "03009998877", "message": "same phone, different owner",
        "consent": True,
    })
    assert r.status_code == 200
    body = r.get_json()
    assert body == {"status": "received"}
    assert "lead_id" not in body

    with read_session(engine) as s:
        lead = s.get(Lead, lead_id)
        assert lead.public_id not in r.get_data(as_text=True)
        count = s.scalar(sa.select(sa.func.count()).select_from(Activity).where(
            Activity.lead_id == lead_id, Activity.type == "inquiry_added"))
        assert count == 1  # same company: the repeat message is kept on the lead
