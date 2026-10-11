import pytest
import os
from leadpilot.db import Lead, read_session

def test_api_leads_assigns_to_default_owner(client, engine, monkeypatch):
    from leadpilot.db import write_session, User
    from werkzeug.security import generate_password_hash
    
    # 1. Setup users: an admin and a specific user
    with write_session(engine) as s:
        s.add(User(email="admin1@api.test", password_hash="h", role="admin"))
        s.add(User(email="defaultowner@api.test", password_hash="h", role="user"))
        
    import sqlalchemy as sa
    
    with read_session(engine) as s:
        admin_id = s.scalar(sa.select(User.id).where(User.email == "admin1@api.test"))
        owner_id = s.scalar(sa.select(User.id).where(User.email == "defaultowner@api.test"))

    # Test 1: By default, falls back to first admin
    r = client.post("/api/leads", json={"name": "A", "phone": "+923001111111", "message": "msg", "consent": True})
    assert r.status_code == 201
    lead_id = r.json["lead_id"]
    with read_session(engine) as s:
        lead = s.scalar(sa.select(Lead).where(Lead.public_id == lead_id))
        assert lead.owner_id == admin_id

    # Test 2: If LEADPILOT_DEFAULT_OWNER_EMAIL is set, uses that user
    monkeypatch.setenv("LEADPILOT_DEFAULT_OWNER_EMAIL", "defaultowner@api.test")
    r = client.post("/api/leads", json={"name": "B", "phone": "+923002222222", "message": "msg2", "consent": True})
    assert r.status_code == 201
    lead_id2 = r.json["lead_id"]
    with read_session(engine) as s:
        lead2 = s.scalar(sa.select(Lead).where(Lead.public_id == lead_id2))
        assert lead2.owner_id == owner_id
