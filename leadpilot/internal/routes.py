"""Internal API used by n8n. Bearer token (polling endpoints) or HMAC (event reports). Never expose publicly."""
from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta
from functools import wraps
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from flask import Blueprint, current_app, jsonify, request
from sqlalchemy.exc import IntegrityError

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
