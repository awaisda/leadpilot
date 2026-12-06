from __future__ import annotations

from types import SimpleNamespace

import sqlalchemy as sa

from leadpilot.ai.lead_tools import (
    get_lead_activity,
    get_lead_details,
    get_lead_statistics,
    get_workflow_status,
    search_leads,
)
from leadpilot.db import Activity, Job, Lead, LeadScore, User, read_session, utcnow, write_session

from .conftest import add_user, make_lead


def _user_id(engine, email: str) -> int:
    with read_session(engine) as s:
        return int(s.scalar(sa.select(User.id).where(User.email == email)))


def _admin():
    return SimpleNamespace(id=1, role="admin")


def test_get_lead_details_returns_current_record(engine):
    add_user(engine, email="owner@x.test", role="user")
    uid = _user_id(engine, "owner@x.test")
    lid = make_lead(
        engine,
        phone="+923001110101",
        name="Current Record",
        owner_id=uid,
        label="hot",
        score=91,
        message="I need a 10 kW system this week.",
    )
    with write_session(engine) as s:
        score = s.scalar(sa.select(LeadScore).where(LeadScore.lead_id == lid))
        score.factors = ["Intent: purchase (+25)", "Urgency: immediate (+20)"]

    data = get_lead_details(engine, SimpleNamespace(id=uid, role="user"), f"L{lid}")

    assert data["found"] is True
    assert data["public_id"]
    assert data["name"] == "Current Record"
    assert data["label"] == "hot"
    assert data["score"] == 91
    assert data["phone"] == "+923001110101"
    assert score.factors[0] in data["score_detail"]["factors"]
    assert data["analysis"]["suggested_action"] == "call_now"


def test_missing_lead_is_not_fabricated(engine):
    data = get_lead_details(engine, _admin(), "L999999")
    assert data["found"] is False
    assert "name" not in data
    assert "score" not in data


def test_owner_scope_hides_another_installers_lead(engine):
    add_user(engine, email="owner_a@x.test", role="user")
    add_user(engine, email="owner_b@x.test", role="user")
    owner = _user_id(engine, "owner_a@x.test")
    other = _user_id(engine, "owner_b@x.test")
    lid = make_lead(engine, phone="+923001110102", name="Private Lead", owner_id=owner)

    viewed_by_other = get_lead_details(engine, SimpleNamespace(id=other, role="user"), f"L{lid}")
    allowed = get_lead_details(engine, SimpleNamespace(id=owner, role="user"), f"L{lid}")
    admin = get_lead_details(engine, _admin(), f"L{lid}")

    assert viewed_by_other["found"] is False
    assert allowed["found"] is True
    assert admin["found"] is True


def test_statistics_are_computed_from_rows(engine):
    make_lead(engine, phone="+923001110201", label="hot", score=90)
    make_lead(engine, phone="+923001110202", label="hot", score=80)
    make_lead(engine, phone="+923001110203", label="warm", score=55)
    lid = make_lead(engine, phone="+923001110204", label="cold", score=10)
    with write_session(engine) as s:
        s.get(Lead, lid).needs_review = True

    data = get_lead_statistics(engine, _admin(), hot_threshold=70, warm_threshold=40)

    assert data["found"] is True
    assert data["total"] == 4
    assert data["by_label"]["hot"] == 2
    assert data["by_label"]["warm"] == 1
    assert data["by_label"]["cold"] == 1
    assert data["needs_review"] == 1
    assert data["thresholds"] == {"hot": 70, "warm": 40}


def test_filters_are_parameterized_and_allow_listed(engine):
    make_lead(engine, phone="+923001110301", name="Uncontacted Lead")
    make_lead(
        engine,
        phone="+923001110302",
        name="Contacted Lead",
        status="contacted",
        contacted_at=utcnow(),
    )
    uncontacted = search_leads(engine, _admin(), uncontacted=True, limit=10)
    bad = search_leads(engine, _admin(), label="not-a-label")
    injection = search_leads(engine, _admin(), query="zzz' OR 'a'='a", limit=10)

    assert uncontacted["total"] == 1
    assert uncontacted["items"][0]["name"] == "Uncontacted Lead"
    assert bad["found"] is False
    assert "label must be one of" in bad["error"]
    assert injection["total"] == 0


def test_activity_returns_real_timeline(engine):
    lid = make_lead(engine, phone="+923001110401", name="Activity Lead")
    with write_session(engine) as s:
        s.add(Activity(lead_id=lid, type="note", actor="user", payload={"text": "Called and left a message."}))

    data = get_lead_activity(engine, _admin(), f"L{lid}")

    assert data["found"] is True
    assert any("Called and left a message" in item["text"] for item in data["activities"])


def test_workflow_status_reads_jobs_without_secrets(engine):
    lid = make_lead(engine, phone="+923001110501", name="Worker Lead", analyzed=False)
    with write_session(engine) as s:
        s.add(Job(lead_id=lid, state="failed", last_error="ProviderError: https://secret.example/v1 failed"))

    data = get_workflow_status(engine, _admin())

    assert data["found"] is True
    assert data["jobs"]["failed"] == 1
    assert data["pending_analysis"] == 1
    assert "secret.example" not in str(data["recent_failures"])
