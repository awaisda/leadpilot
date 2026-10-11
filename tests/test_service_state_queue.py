from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from leadpilot.db import Activity, Followup, Job, Lead, make_engine, read_session, utcnow, write_session
from leadpilot.jobs import queue
from leadpilot.leads.service import RateLimited, create_lead
from leadpilot.leads.state import InvalidTransition, NotPermitted, allowed_next, transition
from leadpilot.phone import InvalidPhone
from leadpilot.schemas import LeadIn
from tests.conftest import make_lead


def lead_in(phone="0300-1234567", **kw):
    return LeadIn(name="Ali", phone=phone, message=kw.pop("message", "solar please"), consent=True, **kw)


def test_create_and_duplicate(engine):
    a = create_lead(engine, lead_in())
    b = create_lead(engine, lead_in("0300 1234567", message="second message"))
    assert (a.status, b.status) == ("created", "duplicate") and a.public_id == b.public_id
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(Lead)) == 1
        assert s.scalar(sa.select(sa.func.count()).select_from(Job)) == 1  # lead and job are created together; no job for the duplicate
        assert s.scalar(sa.select(sa.func.count()).select_from(Activity).where(Activity.type == "inquiry_added")) == 1


def test_invalid_phone_creates_nothing(engine):
    with pytest.raises(InvalidPhone):
        create_lead(engine, lead_in("12345"))
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(Lead)) == 0


def test_closed_lead_does_not_block_new_inquiry(engine):
    first = create_lead(engine, lead_in())
    with write_session(engine) as s:
        s.execute(sa.update(Lead).values(status="lost"))
    again = create_lead(engine, lead_in())
    assert again.status == "created" and again.public_id != first.public_id


def test_20_parallel_submits_create_one_lead(settings, engine, monkeypatch):
    monkeypatch.setattr("leadpilot.leads.service.PHONE_LIMIT_PER_HOUR", 10_000)  # isolate the DB-level dedup from the rate limit

    def submit(_):
        e = make_engine(settings.database_url)
        return create_lead(e, lead_in()).status

    with ThreadPoolExecutor(20) as ex:
        results = list(ex.map(submit, range(20)))
    assert results.count("created") == 1 and results.count("duplicate") == 19


def test_per_phone_hourly_limit(engine):
    create_lead(engine, lead_in())
    create_lead(engine, lead_in())
    create_lead(engine, lead_in())  # 1 created + 2 inquiries
    with pytest.raises(RateLimited):
        create_lead(engine, lead_in())


def test_status_machine(engine):
    lid = make_lead(engine, status="new")
    with write_session(engine) as s:
        lead = s.get(Lead, lid)
        with pytest.raises(InvalidTransition):
            transition(s, lead, "won", is_admin=False)
        transition(s, lead, "contacted", is_admin=False)
        assert lead.contacted_at is not None
        fu = s.scalars(sa.select(Followup).where(Followup.lead_id == lid)).all()
        assert sorted(f.kind for f in fu) == ["call_task", "email"]
        transition(s, lead, "quoted", is_admin=False)
        assert all(f.canceled_at is not None for f in s.scalars(sa.select(Followup)).all())  # leaving contacted cancels follow-ups
        transition(s, lead, "won", is_admin=False)
        assert lead.closed_at is not None
        with pytest.raises(InvalidTransition):
            transition(s, lead, "new", is_admin=True)  # won is terminal


def test_reopen_rules(engine):
    lost = make_lead(engine, status="lost", phone="+923001234567")
    with write_session(engine) as s:
        with pytest.raises(NotPermitted):
            transition(s, s.get(Lead, lost), "new", is_admin=False)
    assert allowed_next("lost", False) == [] and allowed_next("lost", True) == ["new"]
    make_lead(engine, status="new", phone="+923001234567")  # someone else now holds the number
    with pytest.raises(IntegrityError):
        with write_session(engine) as s:
            transition(s, s.get(Lead, lost), "new", is_admin=True)


def test_queue_claim_is_exclusive_across_threads(settings, engine):
    with write_session(engine) as s:
        for i in range(200):
            lid = make_lead_row(s, i)
            s.add(Job(kind="analyze", lead_id=lid))

    def worker(w):
        e = make_engine(settings.database_url)
        got = []
        while (j := queue.claim_job(e, f"w{w}", 60)) is not None:
            got.append(j["id"])
        return got

    with ThreadPoolExecutor(6) as ex:
        out = [i for g in ex.map(worker, range(6)) for i in g]
    assert len(out) == 200 and len(set(out)) == 200


def make_lead_row(s, i):
    lead = Lead(name=f"L{i}", phone_e164=f"+92300{1000000 + i}", message="m", consent_at=utcnow(), created_at=utcnow())
    s.add(lead)
    s.flush()
    return lead.id


def test_lease_expiry_reclaims_a_dead_workers_job(engine):
    lid = make_lead(engine, analyzed=False)
    with write_session(engine) as s:
        s.add(Job(kind="analyze", lead_id=lid))
    t = 1_000_000.0
    first = queue.claim_job(engine, "dead", 60, now=t)
    assert first["attempts"] == 1
    assert queue.claim_job(engine, "other", 60, now=t + 10) is None  # still leased
    again = queue.claim_job(engine, "other", 60, now=t + 61)
    assert again["id"] == first["id"] and again["attempts"] == 2


def test_only_one_active_job_per_lead(engine):
    lid = make_lead(engine, analyzed=False)
    with write_session(engine) as s:
        s.add(Job(kind="analyze", lead_id=lid))
    with pytest.raises(IntegrityError):
        with write_session(engine) as s:
            s.add(Job(kind="analyze", lead_id=lid))
