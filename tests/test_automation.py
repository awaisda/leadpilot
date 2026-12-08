"""n8n side: the notify endpoint, healing after an outage, and the generated workflows."""
import json

import httpx
import sqlalchemy as sa

from leadpilot import mail, n8n_setup
from leadpilot.app import create_app
from leadpilot.db import WebhookEvent, read_session, write_session
from leadpilot.jobs.worker import Worker
from tests.conftest import make_lead


def post(client, settings, **body):
    return client.post("/api/internal/notify", json=body, headers={"Authorization": f"Bearer {settings.internal_token}"})


def public_id(engine, lead_id):
    from leadpilot.db import Lead
    with read_session(engine) as s:
        return s.get(Lead, lead_id).public_id


def test_notify_picks_the_recipient_and_skips_stale_and_fake(settings, engine, monkeypatch):
    sent = []
    monkeypatch.setattr(mail, "send", lambda cfg, to, subject, text: sent.append((to, subject)))
    cfg = settings.with_(smtp_user="office@real-solar.pk", smtp_password="x")
    client = create_app(cfg, csrf_enabled=False, engine=engine).test_client()
    assert client.post("/api/internal/notify", json={"kind": "digest"}).status_code == 401
    assert post(client, cfg, kind="anything").status_code == 400
    fresh = public_id(engine, make_lead(engine, created_ago_min=5))
    old = public_id(engine, make_lead(engine, phone="+923000000002", created_ago_min=3000))
    fake = public_id(engine, make_lead(engine, phone="+923000000003", email="demo@example.com"))
    assert post(client, cfg, kind="hot_lead", public_id=fresh, to="evil@elsewhere.pk").json["sent"] is True
    assert sent == [("office@real-solar.pk", "HOT lead: Test Lead (90)")]
    assert post(client, cfg, kind="hot_lead", public_id=old).json == {"sent": False, "reason": "lead is older than 24 hours"}
    assert post(client, cfg, kind="followup", public_id=fake).json["sent"] is False
    assert len(sent) == 1


def test_notify_reports_a_mail_failure(settings, engine, monkeypatch):
    def broken(*a):
        raise OSError("blocked")
    monkeypatch.setattr(mail, "send", broken)
    cfg = settings.with_(smtp_user="office@real-solar.pk", smtp_password="x")
    client = create_app(cfg, csrf_enabled=False, engine=engine).test_client()
    assert post(client, cfg, kind="digest").status_code == 502
    assert post(client, cfg, kind="error", detail="W2 broke").status_code == 200
    with read_session(engine) as s:
        assert {e.status for e in s.scalars(sa.select(WebhookEvent))} == {"failed"}


def test_events_lost_to_an_outage_are_sent_again(settings, engine, scorer_file):
    lead_id = make_lead(engine)
    with write_session(engine) as s:
        for i, error in enumerate(("ConnectError", "HTTP 500")):
            s.add(WebhookEvent(event_id=f"e{i}", direction="out", type="lead.analyzed", lead_id=lead_id, status="failed", attempts=6, error=error))
    up = [False]
    http = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200 if up[0] else 503)))
    worker = Worker(settings, engine, adapters=[], http=http)

    def states():
        with read_session(engine) as s:
            return [e.status for e in s.scalars(sa.select(WebhookEvent).order_by(WebhookEvent.id))]

    worker.revive_events()
    assert states() == ["failed", "failed"]
    up[0] = True
    worker.revive_events()
    assert states() == ["pending", "failed"]  # a real workflow error still needs a person


def test_generated_workflows_carry_this_machine_and_no_smtp(settings):
    cfg = settings.with_(base_url="http://127.0.0.1:8765", n8n_w1_path="my-hook")
    flows = n8n_setup.workflows(cfg)
    text = json.dumps(flows)
    assert "PASTE_LP_HMAC_SECRET_HERE" not in text and "127.0.0.1:8000" not in text and "emailSend" not in text
    assert flows["W1"]["nodes"][0]["parameters"]["path"] == "my-hook"
    assert all(f["settings"]["errorWorkflow"] == flows["W5"]["id"] for k, f in flows.items() if k != "W5")
    calls = []
    assert n8n_setup.setup(cfg, run=lambda *a: (calls.append(a[0]), (0, ""))[1]) == []
    assert calls == ["import:credentials", "import:workflow"] + ["publish:workflow"] * 5
