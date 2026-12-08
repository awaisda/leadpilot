"""Internal API used by n8n. Bearer token (polling endpoints) or HMAC (event reports). Never expose publicly."""
from __future__ import annotations

import smtplib
import statistics
from datetime import UTC, datetime, timedelta
from functools import wraps
from uuid import uuid4
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from flask import Blueprint, current_app, jsonify, request
from sqlalchemy.exc import IntegrityError

from .. import mail
from ..db import (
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
from ..jobs.worker import app_settings
from ..security import bearer_ok, verify

PKT = ZoneInfo("Asia/Karachi")
bp = Blueprint("internal", __name__, url_prefix="/api/internal")


def _lp():
    return current_app.extensions["lp"]


def bearer_required(fn):
    @wraps(fn)
    def inner(*a, **kw):
        if not bearer_ok(_lp().settings.internal_token, request.headers.get("Authorization", "")):
            return jsonify(error="unauthorized"), 401
        return fn(*a, **kw)

    return inner


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _lead_by_public(session, public_id: str) -> Lead | None:
    return session.scalar(sa.select(Lead).where(Lead.public_id == public_id))


@bp.get("/sla/due")
@bearer_required
def sla_due():
    lp = _lp()
    cfg = app_settings(lp.engine, lp.settings)
    cutoff = utcnow() - timedelta(minutes=int(cfg["sla_minutes"]))
    with read_session(lp.engine) as s:
        rows = s.scalars(sa.select(Lead).where(Lead.label == "hot", Lead.status == "new", Lead.escalated_at.is_(None),
                                               Lead.analysis_state == "done", Lead.created_at <= cutoff).order_by(Lead.created_at)).all()
        out = [{"public_id": r.public_id, "name": r.name, "phone": r.phone_e164, "score": r.score,
                "created_at": _iso(r.created_at), "dashboard_url": f"{lp.settings.base_url}/leads/{r.public_id}",
                "backup_email": cfg.get("backup_email", "")} for r in rows]
    return jsonify(leads=out)


@bp.post("/sla/ack")
@bearer_required
def sla_ack():
    body = request.get_json(silent=True) or {}
    pid = body.get("public_id")
    if not pid:
        return jsonify(error="public_id required"), 400
    with write_session(_lp().engine) as s:
        lead = _lead_by_public(s, pid)
        if lead is None:
            return jsonify(error="not found"), 404
        if lead.escalated_at is None:  # idempotent
            lead.escalated_at = utcnow()
            s.add(Activity(lead_id=lead.id, type="sla_escalated", actor="n8n", payload={}))
    return jsonify(ok=True)


@bp.get("/followups/due")
@bearer_required
def followups_due():
    lp = _lp()
    now = utcnow()
    with read_session(lp.engine) as s:
        rows = s.execute(sa.select(Followup, Lead).join(Lead, Lead.id == Followup.lead_id).where(
            Followup.due_at <= now, Followup.sent_at.is_(None), Followup.canceled_at.is_(None),
            Lead.status == "contacted").order_by(Followup.due_at)).all()
        out = []
        for f, lead in rows:
            if f.kind == "email":
                staff = s.scalar(sa.select(sa.func.count()).select_from(Activity).where(
                    Activity.lead_id == lead.id, Activity.actor == "user", Activity.created_at > lead.contacted_at))
                if staff:
                    continue  # someone already followed up
            an = s.scalar(sa.select(LeadAnalysis).where(LeadAnalysis.lead_id == lead.id))
            out.append({"id": f.id, "kind": f.kind, "public_id": lead.public_id, "name": lead.name, "email": lead.email,
                        "language": (an.extraction or {}).get("language") if an else None,
                        "dashboard_url": f"{lp.settings.base_url}/leads/{lead.public_id}"})
    return jsonify(followups=out)


@bp.post("/followups/<int:fid>/sent")
@bearer_required
def followup_sent(fid: int):
    with write_session(_lp().engine) as s:
        f = s.get(Followup, fid)
        if f is None:
            return jsonify(error="not found"), 404
        if f.sent_at is None:
            f.sent_at = utcnow()
            s.add(Activity(lead_id=f.lead_id, type=f"followup_{f.kind}_sent", actor="n8n", payload={"followup_id": fid}))
    return jsonify(ok=True)


def build_digest(session, date_str: str | None, now: datetime | None = None) -> dict:
    now = now or utcnow()
    day = (datetime.fromisoformat(date_str).date() if date_str else (now.astimezone(PKT) - timedelta(days=1)).date())
    start = datetime(day.year, day.month, day.day, tzinfo=PKT).astimezone(UTC)
    end = start + timedelta(days=1)
    q = lambda *c: session.scalar(sa.select(sa.func.count()).select_from(Lead).where(*c)) or 0  # noqa: E731
    new_n = q(Lead.created_at >= start, Lead.created_at < end)
    hot_n = q(Lead.created_at >= start, Lead.created_at < end, Lead.label == "hot")
    contacted = session.execute(sa.select(Lead.created_at, Lead.contacted_at).where(
        Lead.contacted_at >= start, Lead.contacted_at < end)).all()
    mins = [(c - cr).total_seconds() / 60 for cr, c in contacted]
    median = round(statistics.median(mins)) if mins else None
    top = session.scalars(sa.select(Lead).where(Lead.status.in_(("new", "contacted", "quoted")), Lead.analysis_state == "done")
                          .order_by(Lead.score.desc(), Lead.created_at).limit(5)).all()
    lines = [f"LeadPilot digest for {day.isoformat()} (Asia/Karachi)", "",
             f"New leads: {new_n}", f"Hot leads: {hot_n}",
             f"Median time to first contact: {median} min" if median is not None else "Median time to first contact: n/a",
             "", "Top open leads:"]
    for r in top:
        age_h = int((now - r.created_at).total_seconds() // 3600)
        lines.append(f"- {r.name} | score {r.score} ({r.label}) | {r.status} | {age_h} h old | {_lp().settings.base_url}/leads/{r.public_id}")
    if not top:
        lines.append("- none")
    return {"subject": f"LeadPilot digest {day.isoformat()}: {new_n} new, {hot_n} hot", "text": "\n".join(lines),
            "counts": {"new": new_n, "hot": hot_n, "median_first_contact_min": median}}


@bp.get("/digest")
@bearer_required
def digest():
    try:
        with read_session(_lp().engine) as s:
            return jsonify(build_digest(s, request.args.get("date")))
    except ValueError:
        return jsonify(error="date must be YYYY-MM-DD"), 400


@bp.post("/crm/tasks")
@bearer_required
def crm_task():
    b = request.get_json(silent=True) or {}
    pid, kind, title = b.get("public_id"), str(b.get("kind", ""))[:30], str(b.get("title", ""))[:200]
    if not pid or not kind or not title:
        return jsonify(error="public_id, kind and title are required"), 400
    with write_session(_lp().engine) as s:
        lead = _lead_by_public(s, pid)
        if lead is None:
            return jsonify(error="not found"), 404
        existing = s.scalar(sa.select(CrmTask).where(CrmTask.public_id == pid, CrmTask.kind == kind))
        if existing:
            return jsonify(id=existing.id, created=False)
        t = CrmTask(public_id=pid, lead_id=lead.id, kind=kind, title=title)
        s.add(t)
        s.flush()
        return jsonify(id=t.id, created=True), 201


FOLLOWUP_TEXT = {
    "ur": "السلام علیکم {name}، کیا آپ کو اپنی سولر انکوائری کے بارے میں کوئی سوال ہے؟ اس ای میل کا جواب دیں۔ بند کرنے کے لیے STOP لکھیں۔",
    "roman_ur": "Assalam-o-alaikum {name}, aap ki solar enquiry ke bare mein koi sawal hai? Isi email ka jawab dein. Band karne ke liye STOP likhein.",
    "en": "Assalam-o-alaikum {name},\nDo you have any questions about your solar enquiry? Reply to this email, or reply STOP to opt out.",
}


def _compose(session, kind: str, lead: Lead | None, cfg: dict, detail: str) -> tuple[str, str, str, str]:
    """(recipient, subject, text, reason to skip). The server picks the recipient, so this can never be used as a relay."""
    lp = _lp()
    owner = cfg.get("owner_email") or lp.settings.smtp_user
    if kind == "digest":
        d = build_digest(session, None)
        return owner, d["subject"], d["text"], ""
    if kind == "error":
        return owner, "LeadPilot: an automation workflow failed", detail or "No detail given.", ""
    an = session.scalar(sa.select(LeadAnalysis).where(LeadAnalysis.lead_id == lead.id))
    link = f"{lp.settings.base_url}/leads/{lead.public_id}"
    if kind == "hot_lead":
        body = f"{an.summary if an else ''}\nCity: {lead.city or '-'}\nPhone: {lead.phone_e164}\n{link}"
        stale = "lead is older than 24 hours" if lead.created_at < utcnow() - timedelta(hours=24) else ""
        return owner, f"HOT lead: {lead.name} ({lead.score})", body, stale
    if kind == "sla":
        to = cfg.get("backup_email") or owner
        sent = session.scalars(sa.select(Activity).where(Activity.lead_id == lead.id, Activity.type == "email_sent")).all()
        already = "already emailed by the app" if to == owner and any(a.payload.get("key") == "sla" for a in sent) else ""
        return to, f"Still not contacted: hot lead {lead.name}", f"Please call {lead.phone_e164} now.\n{link}", already
    lang = (an.extraction or {}).get("language") if an else None
    return lead.email or "", "Your solar enquiry", FOLLOWUP_TEXT.get(lang, FOLLOWUP_TEXT["en"]).format(name=lead.name), ""


@bp.post("/notify")
@bearer_required
def notify():
    """n8n asks for a message to be sent. Kinds: hot_lead, sla, followup, digest, error."""
    lp = _lp()
    body = request.get_json(silent=True) or {}
    kind = body.get("kind")
    if kind not in ("hot_lead", "sla", "followup", "digest", "error"):
        return jsonify(error="unknown kind"), 400
    detail = str(body.get("detail", ""))[:300]
    cfg = app_settings(lp.engine, lp.settings)
    with read_session(lp.engine) as s:
        lead = None
        if kind in ("hot_lead", "sla", "followup"):
            lead = _lead_by_public(s, str(body.get("public_id", "")))
            if lead is None:
                return jsonify(error="not found"), 404
        to, subject, text, skip = _compose(s, kind, lead, cfg, detail)
        lead_id = lead.id if lead else None
    if not skip and not mail.configured(lp.settings):
        skip = "email is not set up in .env"
    if not skip and not mail._real(to):
        skip = "no real email address"
    failure = ""
    if not skip:
        try:
            mail.send(lp.settings, to, subject, text)
        except (OSError, smtplib.SMTPException) as e:
            failure = f"email failed: {type(e).__name__}"
    with write_session(lp.engine) as s:
        what = "workflow_error" if kind == "error" else f"{kind}_alert" if kind != "followup" else "followup_mail"
        s.add(WebhookEvent(event_id=str(uuid4()), direction="in", type=what, lead_id=lead_id, attempts=1,
                           status="failed" if failure else "delivered", error=" | ".join(x for x in (failure or skip, detail) if x) or None))
    # an error report is already recorded; answering 502 to it would only loop the error workflow
    if failure and kind != "error":
        return jsonify(error=failure), 502
    return jsonify(sent=not (skip or failure), reason=skip or failure)


@bp.post("/events")
def events():
    """n8n reports what it did. HMAC over the RAW body; unique event id = replay protection."""
    lp = _lp()
    raw = request.get_data()
    ok, reason, eid = verify([lp.settings.hmac_secret, lp.settings.hmac_secret_previous], request.headers, raw)
    if not ok:
        current_app.logger.warning("internal event rejected: %s", reason)
        return jsonify(error="unauthorized"), 401
    body = request.get_json(silent=True) or {}
    etype = str(body.get("type", ""))[:40]
    if etype not in ("alert_sent", "crm_task_created", "workflow_error"):
        return jsonify(error="unknown type"), 400
    try:
        with write_session(lp.engine) as s:
            lead = _lead_by_public(s, body["public_id"]) if body.get("public_id") else None
            s.add(WebhookEvent(event_id=eid, direction="in", type=etype, lead_id=lead.id if lead else None,
                               status="delivered", attempts=1, signature_ok=True, http_status=200,
                               error=str(body.get("detail", ""))[:300] or None))
            if lead:
                s.add(Activity(lead_id=lead.id, type=etype, actor="n8n", payload={"detail": str(body.get("detail", ""))[:300]}))
    except IntegrityError:
        return jsonify(error="replay"), 409
    return jsonify(ok=True), 202
