"""Email: sent once, never to demo addresses, status updates included."""
import sqlalchemy as sa

from leadpilot import mail
from leadpilot.db import Activity, write_session
from tests.conftest import make_lead


def test_confirmation_alert_and_status_are_sent_once(settings, engine, monkeypatch):
    sent = []
    monkeypatch.setattr(mail, "send", lambda s, to, subject, text: sent.append((to, subject, text)))
    real = make_lead(engine, phone="+923000000011", email="buyer@gmail.com")
    make_lead(engine, phone="+923000000012", email="demo@example.com")
    cfg = settings.with_(smtp_user="me@gmail.com", smtp_password="x")

    mail.send_due(engine, cfg, "office@gmail.com")
    assert sorted(t[0] for t in sent) == ["buyer@gmail.com", "office@gmail.com", "office@gmail.com"]
    assert mail.send_due(engine, cfg, "office@gmail.com") == 0

    with write_session(engine) as s:
        s.add(Activity(lead_id=real, type="status_change", actor="user", payload={"from": "new", "to": "contacted"}))
    sent.clear()
    assert mail.send_due(engine, cfg, "office@gmail.com") == 1
    assert sent[0][0] == "buyer@gmail.com" and "Tracking code" in sent[0][2]
    with write_session(engine) as s:
        assert len(s.scalars(sa.select(Activity).where(Activity.type == "email_sent")).all()) == 4


def test_not_configured_means_silent(settings):
    assert not mail.configured(settings)
    assert not mail.configured(settings.with_(smtp_user="me@gmail.com"))


def test_missed_contact_alert_only_while_still_new(settings, engine):
    lead = make_lead(engine, phone="+923000000013", created_ago_min=3000)
    with write_session(engine) as s:
        s.add(Activity(lead_id=lead, type="sla_alert", actor="system", payload={}))
    cfg = settings.with_(smtp_user="me@gmail.com", smtp_password="x")
    assert [d[1] for d in mail.due(engine, cfg, "office@gmail.com")] == ["sla"]
