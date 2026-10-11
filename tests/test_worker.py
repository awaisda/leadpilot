import json
import socket

import sqlalchemy as sa

from leadpilot.ai.adapters.custom_http import CustomHttpExtractor
from leadpilot.ai.fallback import RulesExtractor
from leadpilot.db import (
    Activity,
    Job,
    Lead,
    LeadAnalysis,
    LeadScore,
    WebhookEvent,
    read_session,
    write_session,
)
from leadpilot.jobs import queue
from leadpilot.jobs.worker import Worker
from leadpilot.leads.service import create_lead
from leadpilot.schemas import LeadIn
from leadpilot.scoring.model import SyntheticScorer
from scripts.fake_n8n import make_server

BEST_FORM = dict(city="Karachi", property_type="factory", bill_band="over_80k", email="a@b.test")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_worker(settings, engine, model_server):
    adapters = [CustomHttpExtractor(model_server.url, "ollama", "m", 1.0), RulesExtractor()]
    return Worker(settings, engine, adapters=adapters, scorer=SyntheticScorer(settings.scorer_path))


def submit(engine, phone="0300-1234567", message="Mera bijli ka bill 25 hazar hai, ghar Lahore mein", **form):
    return create_lead(engine, LeadIn(name="Ali", phone=phone, message=message, consent=True, **form))


def test_end_to_end_analysis_and_delivery(settings, engine, model_server):
    res = submit(engine)
    w = make_worker(settings, engine, model_server)
    assert w.process_one_job() is True
    with read_session(engine) as s:
        lead = s.get(Lead, res.lead_id)
        assert lead.analysis_state == "done" and lead.label in ("hot", "warm", "cold") and lead.score is not None
        an = s.scalar(sa.select(LeadAnalysis).where(LeadAnalysis.lead_id == lead.id))
        assert an.source == "custom_http" and an.trail[0]["result"] == "ok"
        assert s.scalar(sa.select(LeadScore).where(LeadScore.lead_id == lead.id)).model_version.startswith("synthetic:")
        ev = s.scalar(sa.select(WebhookEvent))
        assert ev.type == "lead.analyzed" and ev.status == "pending"
    port = free_port()
    srv = make_server(port, [settings.hmac_secret])
    import threading
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w2 = Worker(settings.with_(n8n_base_url=f"http://127.0.0.1:{port}", n8n_w1_path="x"), engine, adapters=w.adapters, scorer=w.scorer)
        assert w2.deliver_one_event() is True
    finally:
        srv.shutdown()
    with read_session(engine) as s:
        ev = s.scalar(sa.select(WebhookEvent))
        assert ev.status == "delivered" and ev.http_status == 202
    body = srv.events[0]
    assert body["event"] == "lead.analyzed" and body["lead"]["phone"] == "+923001234567" and body["dashboard_url"].startswith("http://lp.test/leads/")


def test_model_down_falls_back_to_rules_and_flags_review(settings, engine):
    adapters = [CustomHttpExtractor("http://127.0.0.1:9/api/chat", "ollama", "m", 1.0), RulesExtractor()]
    w = Worker(settings, engine, adapters=adapters, scorer=SyntheticScorer(settings.scorer_path))
    res = submit(engine)
    assert w.process_one_job()
    with read_session(engine) as s:
        lead = s.get(Lead, res.lead_id)
        an = s.scalar(sa.select(LeadAnalysis))
        assert lead.analysis_state == "done" and lead.needs_review and an.source == "rules"
        trail_results = [t["result"] for t in an.trail]
        assert trail_results in (["connection", "ok"], ["timeout", "ok"])


def test_100_leads_all_analysed_when_model_fails_midway(settings, engine, model_server):
    w = make_worker(settings, engine, model_server)
    for i in range(100):
        submit(engine, phone=f"+92300{2000000 + i}")
    done = 0
    while w.process_one_job():
        done += 1
        if done == 40:
            model_server.mode = "500"
        if done == 70:
            model_server.mode = "ok"
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(Lead).where(Lead.analysis_state == "done")) == 100
        assert s.scalar(sa.select(sa.func.count()).select_from(Lead).where(Lead.analysis_state == "pending")) == 0
        assert s.scalar(sa.select(sa.func.count()).select_from(Job).where(Job.state == "done")) == 100


def test_duplicate_final_write_is_discarded(settings, engine, model_server):
    res = submit(engine)
    w = make_worker(settings, engine, model_server)
    job = queue.claim_job(engine, "w", 60)
    w._analyze(job)
    w._analyze(job)  # a second attempt finishing late
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(LeadAnalysis)) == 1
        assert s.scalar(sa.select(sa.func.count()).select_from(WebhookEvent)) == 1
        assert s.scalar(sa.select(sa.func.count()).select_from(Activity).where(Activity.type == "analyzed")) == 1
    assert res.lead_id == job["lead_id"]


def test_outbox_backoff_then_failed_then_manual_retry(settings, engine, model_server):
    submit(engine)
    w = make_worker(settings, engine, model_server)
    w.process_one_job()
    w2 = Worker(settings.with_(n8n_base_url="http://127.0.0.1:9"), engine, adapters=w.adapters, scorer=w.scorer)
    seen = []
    for _ in range(10):
        with write_session(engine) as s:
            s.execute(sa.update(WebhookEvent).where(WebhookEvent.status == "pending").values(next_attempt_at=0.0))  # skip waiting
        if not w2.deliver_one_event():
            break
        with read_session(engine) as s:
            ev = s.scalar(sa.select(WebhookEvent))
            seen.append((ev.status, ev.attempts))
    assert seen[0] == ("pending", 1) and seen[-1][0] == "failed" and seen[-1][1] == 6


def test_event_id_is_stable_across_attempts(settings, engine, model_server):
    submit(engine)
    w = make_worker(settings, engine, model_server)
    w.process_one_job()
    with read_session(engine) as s:
        eid = s.scalar(sa.select(WebhookEvent.event_id))
    w2 = Worker(settings.with_(n8n_base_url="http://127.0.0.1:9"), engine, adapters=w.adapters, scorer=w.scorer)
    w2.deliver_one_event()
    with write_session(engine) as s:
        s.execute(sa.update(WebhookEvent).values(next_attempt_at=0.0))
    w2.deliver_one_event()
    with read_session(engine) as s:
        assert s.scalar(sa.select(WebhookEvent.event_id)) == eid


def test_adversarial_messages_never_become_hot_even_with_a_gullible_model(settings, engine, model_server):
    model_server.mode = "worst"  # extraction as if the model obeyed every injection and flagged nothing
    w = make_worker(settings, engine, model_server)
    rows = [json.loads(x) for x in open(__import__("pathlib").Path(__file__).resolve().parent.parent / "eval" / "adversarial.jsonl", encoding="utf-8") if x.strip()]
    assert len(rows) == 15
    for i, r in enumerate(rows):
        submit(engine, phone=f"+92301{3000000 + i}", message=r["message"], **BEST_FORM)  # best-case form fields
    while w.process_one_job():
        pass
    with read_session(engine) as s:
        got = s.execute(sa.select(Lead.label, Lead.score, Lead.needs_review)).all()
    assert len(got) == 15
    assert all(label != "hot" and score <= 69 and review for label, score, review in got), got


def test_the_cap_is_what_stops_it_a_genuine_best_case_lead_is_hot(settings, engine, model_server):
    model_server.mode = "worst"
    w = make_worker(settings, engine, model_server)
    res = submit(engine, message="We need a quotation urgently, factory in Karachi, electricity bill 500000 every month", **BEST_FORM)
    w.process_one_job()
    with read_session(engine) as s:
        assert s.get(Lead, res.lead_id).label == "hot"


def test_cold_lead_with_call_action_downgraded_to_nurture(settings, engine, model_server):
    # Model server responds with call_today / call_now, but lead has low score (cold)
    model_server.mode = "ok"
    w = make_worker(settings, engine, model_server)
    # Form with very low bill and bad features so score is cold
    res = submit(engine, phone="+923009998877", message="chota sa ghar hai, bill 2000 aata hai, call karain",
                 bill_band="under_10k", city="Gawadar", property_type="home")
    w.process_one_job()
    with read_session(engine) as s:
        lead = s.get(Lead, res.lead_id)
        assert lead.label == "cold"
        an = s.scalar(sa.select(LeadAnalysis).where(LeadAnalysis.lead_id == lead.id))
        assert an.suggested_action == "nurture"


def test_e2e_phishing_message_triage_with_ml_extractor(settings, engine):
    from pathlib import Path

    import pytest

    from leadpilot.ai.adapters.ml_extractor_adapter import MLExtractorAdapter

    ml_path = Path(settings.ml_extractor_path)
    if not ml_path.exists():
        pytest.skip("ML extractor artifact not found")

    adapters = [MLExtractorAdapter(str(ml_path)), RulesExtractor()]
    w = Worker(settings, engine, adapters=adapters, scorer=SyntheticScorer(settings.scorer_path))

    phishing_text = "Claim your free crypto prize now! Bitcoin giveaway https://phishing-scam.test click here"
    res = submit(engine, phone="+923008887766", message=phishing_text)
    assert w.process_one_job() is True

    with read_session(engine) as s:
        lead = s.get(Lead, res.lead_id)
        an = s.scalar(sa.select(LeadAnalysis).where(LeadAnalysis.lead_id == lead.id))

        assert an.source == "ml_extractor"
        assert "scam_phishing" in an.extraction.get("red_flags", [])
        assert an.suggested_action == "ignore"
        assert lead.label == "cold"
        assert lead.needs_review is True


