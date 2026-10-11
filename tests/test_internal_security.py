import hashlib
import hmac
import json
import re
import time
from datetime import timedelta
from pathlib import Path

import sqlalchemy as sa

from leadpilot.app import create_app
from leadpilot.db import (
    Activity,
    CrmTask,
    Followup,
    Lead,
    LeadAnalysis,
    WebhookEvent,
    read_session,
    utcnow,
    write_session,
)
from leadpilot.security import bearer_ok, sign, signature_headers, verify
from tests.conftest import add_user, login, make_lead

TOKEN = {"Authorization": "Bearer test-token"}
VEC = json.loads((Path(__file__).parent / "vectors" / "hmac.json").read_text())


# ---- HMAC -------------------------------------------------------------------------------------
def test_vector_matches_independent_computation():
    msg = f"{VEC['timestamp']}.{VEC['event_id']}.".encode() + VEC["body"].encode()
    assert VEC["expected_hex"] == hmac.new(VEC["secret"].encode(), msg, hashlib.sha256).hexdigest()
    assert sign(VEC["secret"], VEC["timestamp"], VEC["event_id"], VEC["body"].encode()) == VEC["expected_hex"]
    assert sign(VEC["secret"], VEC["timestamp"], VEC["event_id"], VEC["body"].encode() + b" ") != VEC["expected_hex"]  # one byte


def test_verify_matrix():
    raw = b'{"a":1}'
    h = signature_headers("s", "eid-1", raw)
    assert verify(["s"], h, raw)[0]
    assert verify(["s"], h, raw + b" ")[1] == "bad_signature"
    assert verify(["other"], h, raw)[1] == "bad_signature"
    assert verify(["s"], {}, raw)[1] == "missing_headers"
    assert verify(["s"], h, raw, now=time.time() + 600)[1] == "stale_timestamp"
    assert verify(["s"], {**h, "X-LP-Timestamp": "abc"}, raw)[1] == "bad_timestamp"
    assert verify(["new", "s"], h, raw)[0]  # previous-secret acceptance
    assert not bearer_ok("t", "Bearer wrong") and not bearer_ok("t", "t") and bearer_ok("t", "Bearer t")


def post_event(client, body: dict, secret="test-hmac-secret", eid="e-1", raw=None):
    raw = raw if raw is not None else json.dumps(body).encode()
    return client.post("/api/internal/events", data=raw, headers=signature_headers(secret, eid, raw))


def test_events_endpoint_signature_and_replay(client, engine):
    lid = make_lead(engine)
    with read_session(engine) as s:
        pid = s.get(Lead, lid).public_id
    body = {"type": "alert_sent", "public_id": pid}
    assert post_event(client, body, secret="wrong").status_code == 401
    assert client.post("/api/internal/events", json=body).status_code == 401
    assert post_event(client, body, eid="e-ok").status_code == 202
    assert post_event(client, body, eid="e-ok").status_code == 409  # replay inside the window
    assert post_event(client, body, secret="old-hmac-secret", eid="e-prev").status_code == 202  # previous secret still accepted
    raw = json.dumps(body).encode()
    h = signature_headers("test-hmac-secret", "e-t", raw)
    assert client.post("/api/internal/events", data=raw + b" ", headers=h).status_code == 401  # tampered
    stale = signature_headers("test-hmac-secret", "e-s", raw, now=int(time.time()) - 900)
    assert client.post("/api/internal/events", data=raw, headers=stale).status_code == 401
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(Activity).where(Activity.type == "alert_sent")) == 2


def test_internal_endpoints_need_bearer(client):
    for path in ("/api/internal/sla/due", "/api/internal/followups/due", "/api/internal/digest"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.post("/api/internal/sla/ack", json={"public_id": "x"}).status_code == 401
    assert client.post("/api/internal/crm/tasks", json={}).status_code == 401


# ---- polling endpoints used by n8n --------------------------------------------------------------
def test_sla_due_and_ack_is_idempotent(client, engine):
    old = make_lead(engine, phone="+923001111111", created_ago_min=120)
    make_lead(engine, phone="+923002222222", created_ago_min=5)  # not late yet
    make_lead(engine, phone="+923003333333", label="warm", score=50)  # not hot
    make_lead(engine, phone="+923004444444", status="contacted")  # already handled
    due = client.get("/api/internal/sla/due", headers=TOKEN).json["leads"]
    assert len(due) == 1
    pid = due[0]["public_id"]
    assert client.post("/api/internal/sla/ack", json={"public_id": pid}, headers=TOKEN).status_code == 200
    assert client.post("/api/internal/sla/ack", json={"public_id": pid}, headers=TOKEN).status_code == 200
    assert client.get("/api/internal/sla/due", headers=TOKEN).json["leads"] == []
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(Activity).where(Activity.type == "sla_escalated")) == 1
    assert old


def test_followups_due_rules(client, engine):
    t0 = utcnow() - timedelta(days=2)
    quiet = make_lead(engine, phone="+923005550001", status="contacted", contacted_at=t0, email="q@x.test")
    busy = make_lead(engine, phone="+923005550002", status="contacted", contacted_at=t0, email="b@x.test")
    closed = make_lead(engine, phone="+923005550003", status="won", contacted_at=t0)
    with write_session(engine) as s:
        for lid, kind in ((quiet, "email"), (busy, "email"), (closed, "email"), (quiet, "call_task")):
            s.add(Followup(lead_id=lid, kind=kind, due_at=utcnow() - timedelta(hours=1)))
        s.add(Followup(lead_id=quiet, kind="email", due_at=utcnow() + timedelta(days=1)))  # not due
        s.add(Activity(lead_id=busy, type="note", actor="user", payload={}, created_at=t0 + timedelta(hours=5)))
    got = client.get("/api/internal/followups/due", headers=TOKEN).json["followups"]
    assert sorted((g["kind"], g["email"]) for g in got) == [("call_task", "q@x.test"), ("email", "q@x.test")]
    fid = got[0]["id"]
    assert client.post(f"/api/internal/followups/{fid}/sent", headers=TOKEN).status_code == 200
    assert client.post(f"/api/internal/followups/{fid}/sent", headers=TOKEN).status_code == 200
    assert len(client.get("/api/internal/followups/due", headers=TOKEN).json["followups"]) == 1


def test_crm_tasks_find_or_create_and_digest(client, engine):
    lid = make_lead(engine)
    with read_session(engine) as s:
        pid = s.get(Lead, lid).public_id
    body = {"public_id": pid, "kind": "hot_lead", "title": "Call Test Lead"}
    assert client.post("/api/internal/crm/tasks", json=body, headers=TOKEN).status_code == 201
    r2 = client.post("/api/internal/crm/tasks", json=body, headers=TOKEN)
    assert r2.status_code == 200 and r2.json["created"] is False
    assert client.post("/api/internal/crm/tasks", json={**body, "public_id": "nope"}, headers=TOKEN).status_code == 404
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(CrmTask)) == 1
    d = client.get("/api/internal/digest", headers=TOKEN).json
    assert d["subject"].startswith("LeadPilot digest") and "Top open leads" in d["text"] and "Test summary" not in d["text"]
    assert client.get("/api/internal/digest?date=garbage", headers=TOKEN).status_code == 400


# ---- web security --------------------------------------------------------------------------------
def test_honeypot_stores_nothing_and_oversize_is_413(client, engine):
    r = client.post("/api/leads", json=dict(name="Bot", phone="0300-1234567", message="x", consent=True, website="http://spam"))
    assert r.status_code == 201
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(Lead)) == 0
    assert client.post("/api/leads", data=b"x" * 20_000, content_type="application/json").status_code == 413


def test_api_validation(client):
    assert client.post("/api/leads", json=dict(name="A", phone="0300-1234567", message="m", consent=False)).status_code == 400
    assert client.post("/api/leads", json=dict(name="A", phone="12345", message="m", consent=True)).json["errors"]["phone"]
    assert client.post("/api/leads", data="[1]", content_type="application/json").status_code == 400
    assert client.post("/api/leads", json=dict(name="A", phone="0300-1234567", message="m", consent=True, email="nope")).status_code == 400


def test_rate_limit_returns_429(settings, engine):
    app = create_app(settings.with_(ratelimit_enabled=True), csrf_enabled=False, engine=engine)
    c = app.test_client()
    codes = [c.post("/api/leads", json=dict(name="A", phone=f"+92300{4000000 + i}", message="m", consent=True)).status_code for i in range(7)]
    assert codes[:5] == [201] * 5 and 429 in codes[5:]


def test_login_required_and_roles(app, engine, client):
    assert client.get("/leads").status_code == 302 and "/login" in client.get("/leads").headers["Location"]
    assert client.get("/dashboard").status_code == 302
    email, pw = add_user(engine, "agent@x.test", "agent")
    assert login(client, email, "wrong-password-1").status_code == 401
    assert login(client, email, pw).status_code == 302
    assert client.get("/dashboard").status_code == 200
    assert client.get("/settings").status_code == 403
    lid = make_lead(engine)
    with read_session(engine) as s:
        pid = s.get(Lead, lid).public_id
    assert client.post(f"/leads/{pid}/delete").status_code == 403


def test_open_redirect_blocked(client, engine):
    email, pw = add_user(engine)
    r = client.post("/login?next=//evil.example", data={"email": email, "password": pw})
    assert r.headers["Location"].endswith("/admin")


def test_csrf_enforced_when_enabled(settings, engine):
    app = create_app(settings, csrf_enabled=True, engine=engine)
    c = app.test_client()
    email, pw = add_user(engine)
    assert c.post("/login", data={"email": email, "password": pw}).status_code == 400  # missing token
    token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/login").text).group(1)
    assert c.post("/login", data={"email": email, "password": pw, "csrf_token": token}).status_code == 302
    lid = make_lead(engine)
    with read_session(engine) as s:
        pid = s.get(Lead, lid).public_id
    assert c.post(f"/leads/{pid}/status", data={"to": "contacted"}).status_code == 400
    assert c.post(f"/leads/{pid}/status", data={"to": "contacted"}, headers={"X-CSRFToken": token}).status_code == 302
    assert c.post("/api/leads", json=dict(name="A", phone="0300-7654321", message="m", consent=True)).status_code == 201  # public intake is exempt


def test_untrusted_text_is_escaped(admin_client, engine):
    evil = "<script>alert(1)</script>"
    lid = make_lead(engine, name=evil, message=evil)
    with write_session(engine) as s:
        s.execute(sa.update(LeadAnalysis).values(summary=evil))
        pid = s.get(Lead, lid).public_id
        s.add(Activity(lead_id=lid, type="note", actor="user", payload={"text": evil}))
    for path in (f"/leads/{pid}", "/leads", "/dashboard"):
        html = admin_client.get(path).text
        assert "<script>alert(1)" not in html and "&lt;script&gt;" in html, path


def test_headers_csp_and_no_inline_script(admin_client):
    r = admin_client.get("/dashboard")
    csp = r.headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp and "frame-ancestors 'none'" in csp
    assert not re.search(r"<script(?![^>]*\bsrc=)", r.text) and " style=" not in r.text


def test_status_change_and_delete_via_ui(admin_client, engine):
    lid = make_lead(engine)
    with read_session(engine) as s:
        pid = s.get(Lead, lid).public_id
    assert admin_client.post(f"/leads/{pid}/status", data={"to": "won"}).status_code == 409  # illegal move
    assert admin_client.post(f"/leads/{pid}/status", data={"to": "contacted"}).status_code == 302
    assert admin_client.post(f"/leads/{pid}/note", data={"text": "called, will call back"}).status_code == 302
    assert "called, will call back" in admin_client.get(f"/leads/{pid}").text
    assert admin_client.post(f"/leads/{pid}/delete").status_code == 302
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(Lead)) == 0
        assert s.scalar(sa.select(sa.func.count()).select_from(Followup)) == 0  # cascade


def test_settings_validation_and_retry_failed_event(admin_client, engine):
    assert admin_client.post("/settings", data=dict(hot_threshold=40, warm_threshold=70, sla_minutes=30)).status_code == 400
    ok = admin_client.post("/settings", data=dict(hot_threshold=80, warm_threshold=50, sla_minutes=15, owner_email="o@x.test", backup_email="b@x.test"))
    assert ok.status_code == 200 and "Settings saved" in ok.text
    lid = make_lead(engine)
    with write_session(engine) as s:
        s.add(WebhookEvent(event_id="ev-1", direction="out", type="lead.analyzed", lead_id=lid, status="failed", attempts=6))
        eid = s.scalar(sa.select(WebhookEvent.id))
    assert admin_client.post(f"/automation/{eid}/retry").status_code == 302
    with read_session(engine) as s:
        assert s.get(WebhookEvent, eid).status == "pending"
