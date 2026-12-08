"""One worker process: analysis jobs + outbox delivery. No DB write-transaction is ever open during a model call."""
from __future__ import annotations

import json
import logging
import os
import signal
import smtplib
import time
import uuid
from datetime import timedelta

import httpx
import sqlalchemy as sa

from .. import mail
from ..ai.base import ExtractionContext
from ..ai.chain import build_adapters, run_chain
from ..ai.fallback import RulesExtractor
from ..ai.prompt import PROMPT_VERSION
from ..config import Settings
from ..db import (
    Activity,
    AppSetting,
    Job,
    Lead,
    LeadAnalysis,
    LeadScore,
    WebhookEvent,
    read_session,
    utcnow,
    write_session,
)
from ..leads.assign import notify
from ..schemas import SCHEMA_VERSION
from ..scoring.features import build_features
from ..scoring.model import load_scorer, score_lead
from ..security import signature_headers
from . import queue

log = logging.getLogger("leadpilot.worker")
BACKOFF = [30, 120, 600, 3600, 21600]

# Set when a graceful-shutdown signal is received
_stop = False


def _handle_stop(signum, frame):  # noqa: ARG001
    global _stop
    _stop = True
    log.info("worker received signal %s — stopping after current tick", signum)


def app_settings(engine, settings: Settings) -> dict:
    out = {"hot_threshold": settings.hot_threshold, "warm_threshold": settings.warm_threshold,
           "sla_minutes": settings.sla_minutes, "owner_email": "", "backup_email": ""}
    with read_session(engine) as s:
        for row in s.scalars(sa.select(AppSetting)):
            out[row.key] = row.value.get("v") if isinstance(row.value, dict) else row.value
    return out


class Worker:
    def __init__(self, settings: Settings, engine, adapters=None, scorer=None, http: httpx.Client | None = None):
        self.s, self.engine = settings, engine
        self.adapters = adapters if adapters is not None else build_adapters(settings)
        self.scorer = scorer if scorer is not None else load_scorer(settings)
        self.http = http or httpx.Client(timeout=10.0, follow_redirects=False)
        self.id = f"w{os.getpid()}"

    # ---- analysis -------------------------------------------------------------------------
    def process_one_job(self) -> bool:
        job = queue.claim_job(self.engine, self.id, self.s.job_lease_s)
        if not job:
            return False
        try:
            self._analyze(job)
        except Exception as e:
            log.exception("job %s failed", job["id"])
            if job["attempts"] >= self.s.job_max_attempts + 1:
                queue.fail_job(self.engine, job["id"], f"{type(e).__name__}: {e}")
            else:
                queue.retry_job(self.engine, job["id"], f"{type(e).__name__}: {e}", job["attempts"])
        return True

    def _analyze(self, job: dict) -> None:
        with read_session(self.engine) as s:
            lead = s.get(Lead, job["lead_id"])
            if lead is None or lead.analysis_state == "done":
                lead = None
            else:
                form = {"city": lead.city, "bill_band": lead.bill_band, "property_type": lead.property_type,
                        "email": lead.email}
                text = lead.message
        if lead is None:
            self._finish_job_only(job["id"])
            return
        ctx = ExtractionContext(city=form["city"], bill_band=form["bill_band"], property_type=form["property_type"])
        last_error = None
        if job["attempts"] >= self.s.job_max_attempts:  # model path kept failing: rules answer so the lead is analysed
            adapters, last_error = [RulesExtractor()], "max attempts reached; rules extractor used"
        else:
            adapters = self.adapters
        res = run_chain(adapters, text, ctx, hybrid=self.s.hybrid)  # NO transaction open here
        feats, review2, resolved = build_features(form, res.extraction)
        cfg = app_settings(self.engine, self.s)
        sc = score_lead(self.scorer, feats, resolved, injection="injection_attempt" in res.extraction.red_flags,
                        hot_t=int(cfg["hot_threshold"]), warm_t=int(cfg["warm_threshold"]),
                        extraction=res.extraction)
        now = utcnow()
        safe_feats = {k: (None if v != v else v) for k, v in feats.items()}  # NaN -> null for JSON
        if sc.caps:
            safe_feats["caps"] = sc.caps
        action = res.extraction.suggested_action
        if sc.label == "cold" and action in ("call_now", "call_today"):
            action = "nurture"
        ext_dump = res.extraction.model_dump()
        ext_dump["suggested_action"] = action
        with write_session(self.engine) as s:
            done = s.execute(sa.update(Lead).where(Lead.id == job["lead_id"], Lead.analysis_state == "pending").values(
                score=sc.score, label=sc.label, needs_review=bool(res.needs_review or review2 or sc.needs_review),
                analyzed_at=now, analysis_state="done"))
            if done.rowcount == 0:  # another attempt already finished: discard this result
                s.execute(sa.text("UPDATE jobs SET state='done', locked_until=NULL WHERE id=:i"), {"i": job["id"]})
                return
            s.add(LeadAnalysis(lead_id=job["lead_id"], source=res.source, extraction=ext_dump,
                               summary=res.extraction.summary, suggested_action=action,
                               model=res.model, prompt_version=PROMPT_VERSION, schema_version=SCHEMA_VERSION,
                               trail=res.trail, latency_ms=res.latency_ms, error=last_error))
            s.add(LeadScore(lead_id=job["lead_id"], score=sc.score, label=sc.label, p_hot=sc.p_hot, factors=sc.factors,
                            features=safe_feats, model_version=getattr(self.scorer, "version", "")))
            s.add(Activity(lead_id=job["lead_id"], type="analyzed", actor="system", created_at=now,
                           payload={"source": res.source, "label": sc.label, "score": sc.score}))
            s.add(WebhookEvent(event_id=str(uuid.uuid4()), direction="out", type="lead.analyzed",
                               lead_id=job["lead_id"], status="pending", attempts=0, next_attempt_at=time.time()))
            if sc.label == "hot":
                lead = s.get(Lead, job["lead_id"])
                notify(s, lead.owner_id, f"Hot lead: {lead.name} (score {sc.score})", lead)
            s.execute(sa.text("UPDATE jobs SET state='done', locked_until=NULL WHERE id=:i"), {"i": job["id"]})

        # Index for semantic search
        from ..search import index_lead
        index_lead(self.engine, job["lead_id"])

    def _finish_job_only(self, job_id: int) -> None:
        with write_session(self.engine) as s:
            s.execute(sa.text("UPDATE jobs SET state='done', locked_until=NULL WHERE id=:i"), {"i": job_id})

    # ---- outbox ---------------------------------------------------------------------------
    def build_payload(self, lead_id: int, event_id: str, etype: str) -> bytes:
        with read_session(self.engine) as s:
            lead = s.get(Lead, lead_id)
            an = s.scalar(sa.select(LeadAnalysis).where(LeadAnalysis.lead_id == lead_id))
            sc = s.scalar(sa.select(LeadScore).where(LeadScore.lead_id == lead_id))
            if lead is None or sc is None:
                raise LookupError("lead or score missing")
            ext = an.extraction or {} if an else {}
            body = {
                "event": etype, "event_id": event_id,
                "lead": {"public_id": lead.public_id, "name": lead.name, "phone": lead.phone_e164, "email": lead.email,
                         "city": lead.city, "score": sc.score, "label": sc.label, "summary": an.summary if an else "",
                         "suggested_action": an.suggested_action if an else "", "needs_review": lead.needs_review,
                         "language": ext.get("language"), "intent": ext.get("intent"),
                         "factors": sc.factors, "status": lead.status},
                "dashboard_url": f"{self.s.base_url}/leads/{lead.public_id}",
            }
        return json.dumps(body, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode()

    def deliver_one_event(self) -> bool:
        ev = queue.claim_event(self.engine)
        if not ev:
            return False
        status, http_status, err = "pending", None, None
        try:
            raw = self.build_payload(ev["lead_id"], ev["event_id"], ev["type"])
            headers = signature_headers(self.s.hmac_secret, ev["event_id"], raw)
            if self.s.n8n_header_token:
                headers["X-LP-Auth"] = self.s.n8n_header_token
            r = self.http.post(f"{self.s.n8n_base_url}/webhook/{self.s.n8n_w1_path}", content=raw, headers=headers)
            http_status = r.status_code
            if 200 <= r.status_code < 300:
                status = "delivered"
            else:
                err = f"HTTP {r.status_code}"
        except LookupError as e:
            status, err = "failed", str(e)
        except httpx.HTTPError as e:
            err = type(e).__name__
        with write_session(self.engine) as s:
            vals = {"http_status": http_status, "error": err, "locked_until": None}
            if status == "pending":
                if ev["attempts"] > len(BACKOFF):
                    status = "failed"
                else:
                    vals["next_attempt_at"] = time.time() + BACKOFF[min(ev["attempts"] - 1, len(BACKOFF) - 1)]
            vals["status"] = status
            s.execute(sa.update(WebhookEvent).where(WebhookEvent.id == ev["id"]).values(**vals))
            if status == "delivered":
                s.add(Activity(lead_id=ev["lead_id"], type="n8n_notified", actor="system", payload={"http": http_status}))
        log.info("event %s -> %s (%s)", ev["event_id"][:8], status, err or f"http {http_status}")
        return True

    # ---- built-in automation (works even when n8n is not running) --------------------------
    def housekeeping(self) -> None:
        """Heartbeat for the admin page, and one in-app alert per hot lead nobody contacted in time."""
        sla = int(app_settings(self.engine, self.s)["sla_minutes"])
        now = utcnow()
        with write_session(self.engine) as s:
            s.merge(AppSetting(key="worker_heartbeat", value={"v": now.isoformat()}))
            # a lead left "pending" with no job would never be analysed
            for lead_id in s.scalars(sa.select(Lead.id).where(
                    Lead.analysis_state == "pending", ~sa.exists().where(Job.lead_id == Lead.id))).all():
                s.add(Job(kind="analyze", lead_id=lead_id, state="queued", run_after=0.0))
            late = s.scalars(sa.select(Lead).where(
                Lead.label == "hot", Lead.status == "new", Lead.created_at <= now - timedelta(minutes=sla),
                ~sa.exists().where(Activity.lead_id == Lead.id, Activity.type == "sla_alert"))).all()
            for lead in late:
                notify(s, None, f"SLA missed: hot lead {lead.name} not contacted", lead)
                if lead.owner_id:
                    notify(s, lead.owner_id, f"Call now: {lead.name} is waiting", lead)
                s.add(Activity(lead_id=lead.id, type="sla_alert", actor="system", payload={}))

    def revive_events(self) -> None:
        """Events that failed or are waiting because n8n was switched off go out as soon as it answers."""
        lost = sa.and_(WebhookEvent.direction == "out", WebhookEvent.status.in_(("failed", "pending")), WebhookEvent.error == "ConnectError")
        with read_session(self.engine) as s:
            if not s.scalar(sa.select(WebhookEvent.id).where(lost).limit(1)):
                return
        try:
            if self.http.get(f"{self.s.n8n_base_url}/healthz", timeout=2.0).status_code != 200:
                return
        except httpx.HTTPError:
            return
        with write_session(self.engine) as s:
            n = s.execute(sa.update(WebhookEvent).where(lost).values(status="pending", attempts=0, next_attempt_at=0.0,
                                                                      locked_until=None, error=None)).rowcount
        log.info("n8n is back: %s event(s) queued again", n)

    def send_mail(self) -> None:
        if not mail.configured(self.s) or time.monotonic() < getattr(self, "_mail_after", 0):
            return
        try:
            mail.send_due(self.engine, self.s, app_settings(self.engine, self.s)["owner_email"] or self.s.smtp_user)
        except (OSError, smtplib.SMTPException) as e:
            # wait before retrying so a wrong password does not get the account locked
            self._mail_after = time.monotonic() + 600
            log.warning("email failed: %s", type(e).__name__)

    def tick(self) -> bool:
        if time.monotonic() >= getattr(self, "_next_chores", 0):
            self._next_chores = time.monotonic() + 30
            self.housekeeping()
            self.revive_events()
            self.send_mail()
        did = self.process_one_job()
        did = self.deliver_one_event() or did
        return did

    def run_forever(self, idle_s: float = 0.5) -> None:
        """Main worker loop. Exits cleanly on KeyboardInterrupt or SIGTERM."""
        # Register SIGTERM handler (SIGTERM is not available on Windows as a signal
        # we can catch, but it won't crash either)
        try:
            signal.signal(signal.SIGTERM, _handle_stop)
        except (OSError, ValueError):
            pass  # not available in all environments

        log.info("worker %s started (chain=%s)", self.id, [a.name for a in self.adapters])
        try:
            while not _stop:
                try:
                    if not self.tick():
                        time.sleep(idle_s)
                except Exception:
                    log.exception("worker loop error")
                    time.sleep(2)
        except KeyboardInterrupt:
            pass
        finally:
            log.info("worker %s stopped", self.id)
