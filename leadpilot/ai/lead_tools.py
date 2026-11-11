"""Read-only, authorization-aware data tools for the LeadPilot assistant.

Every function takes an explicit ``user`` and applies the same ownership rule as
the web UI: both admins and installers can see all leads. Nothing here
writes to the database and no function accepts raw SQL.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa

from ..db import (
    OPEN_STATUSES,
    Activity,
    Job,
    Lead,
    LeadAnalysis,
    LeadScore,
    User,
    WebhookEvent,
    read_session,
    utcnow,
)
from ..leads.state import allowed_next
from ..phone import InvalidPhone, normalize_phone

LABELS = ("hot", "warm", "cold")
STATUSES = ("new", "contacted", "quoted", "won", "lost")
MAX_LIMIT = 25
MAX_QUERY = 200


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat(timespec="seconds") if value else None


def _scope(user: Any) -> list:
    uid = getattr(user, "id", None)
    if uid is None and getattr(user, "role", "") != "admin":
        return [sa.false()]
    return []


def _candidate(lead: Lead) -> dict:
    return {
        "public_id": lead.public_id,
        "name": lead.name,
        "city": lead.city,
        "status": lead.status,
        "label": lead.label,
        "score": lead.score,
    }


def _resolve_lead(session, user: Any, identifier: str) -> tuple[Lead | None, list[Lead]]:
    ident = (identifier or "").strip()
    if not ident:
        return None, []
    scope = _scope(user)

    id_match = re.fullmatch(r"(?:L|#)\s*(\d{1,9})", ident, flags=re.IGNORECASE)
    if id_match:
        lead = session.scalar(sa.select(Lead).where(Lead.id == int(id_match.group(1)), *scope))
        return lead, []

    lead = session.scalar(sa.select(Lead).where(Lead.public_id == ident, *scope))
    if lead is not None:
        return lead, []

    # A UUID/legacy public-id prefix is convenient in chat, but never guess when
    # more than one record matches.
    if len(ident) >= 6 and " " not in ident:
        rows = session.scalars(
            sa.select(Lead).where(Lead.public_id.startswith(ident, autoescape=True), *scope).limit(6)
        ).all()
        if len(rows) == 1:
            return rows[0], []
        if len(rows) > 1:
            return None, rows

    rows = session.scalars(
        sa.select(Lead).where(sa.func.lower(Lead.name) == ident.lower(), *scope).limit(6)
    ).all()
    if len(rows) == 1:
        return rows[0], []
    return None, rows


def _lead_payload(session, lead: Lead, user: Any) -> dict:
    analysis = session.scalar(sa.select(LeadAnalysis).where(LeadAnalysis.lead_id == lead.id))
    score_row = session.scalar(sa.select(LeadScore).where(LeadScore.lead_id == lead.id))
    owner = session.get(User, lead.owner_id) if lead.owner_id else None
    extraction = dict(analysis.extraction or {}) if analysis else {}
    factors = list(score_row.factors or []) if score_row else []
    caps = list((score_row.features or {}).get("caps", [])) if score_row else []
    activity_count = session.scalar(
        sa.select(sa.func.count()).select_from(Activity).where(Activity.lead_id == lead.id)
    ) or 0

    return {
        "found": True,
        "public_id": lead.public_id,
        "name": lead.name,
        "phone": lead.phone_e164,
        "email": lead.email,
        "city": lead.city or extraction.get("city"),
        "message": lead.message,
        "status": lead.status,
        "analysis_state": lead.analysis_state,
        "label": lead.label,
        "score": lead.score,
        "needs_review": bool(lead.needs_review),
        "source": lead.source,
        "created_at": _iso(lead.created_at),
        "analyzed_at": _iso(lead.analyzed_at),
        "contacted_at": _iso(lead.contacted_at),
        "closed_at": _iso(lead.closed_at),
        "owner": {"email": owner.email, "name": owner.name} if owner else None,
        "analysis": {
            "source": analysis.source if analysis else None,
            "model": analysis.model if analysis else None,
            "summary": analysis.summary if analysis else None,
            "suggested_action": analysis.suggested_action if analysis else None,
            "language": extraction.get("language"),
            "intent": extraction.get("intent"),
            "urgency": extraction.get("urgency"),
            "property_type": extraction.get("property_type"),
            "budget_signal": extraction.get("budget_signal"),
            "monthly_bill_pkr": extraction.get("monthly_bill_pkr"),
            "system_size_kw": extraction.get("system_size_kw"),
            "red_flags": extraction.get("red_flags") or [],
            "confidence": extraction.get("confidence"),
        } if analysis else None,
        "score_detail": {
            "value": score_row.score if score_row else lead.score,
            "label": score_row.label if score_row else lead.label,
            "factors": factors,
            "caps": caps,
            "model_version": score_row.model_version if score_row else None,
        } if score_row else None,
        "next_statuses": allowed_next(lead.status, getattr(user, "role", "") == "admin"),
        "activity_count": activity_count,
        "detail_url": f"/leads/{lead.public_id}",
        "data_freshness": _iso(utcnow()),
    }


def get_lead_details(engine, user: Any, identifier: str) -> dict:
    """Return one authorized lead with its analysis, score and next moves."""
    if not (identifier or "").strip():
        return {"found": False, "error": "A lead ID or exact name is required."}
    with read_session(engine) as s:
        lead, ambiguous = _resolve_lead(s, user, identifier)
        if ambiguous:
            return {
                "found": False,
                "ambiguous": True,
                "identifier": identifier,
                "candidates": [_candidate(item) for item in ambiguous],
            }
        if lead is None:
            return {"found": False, "identifier": identifier}
        return _lead_payload(s, lead, user)


def _activity_text(activity: Activity) -> str:
    payload = activity.payload or {}
    if activity.type == "note":
        return str(payload.get("text") or "")[:1000]
    if activity.type == "inquiry_added":
        return "New enquiry: " + str(payload.get("message") or "")[:800]
    if activity.type == "status_change":
        return f"Status {payload.get('from')} to {payload.get('to')}"
    if activity.type == "analyzed":
        return f"Analyzed by {payload.get('source')}: {payload.get('label')} {payload.get('score')}"
    if activity.type == "created":
        return f"Lead created via {payload.get('source') or 'unknown'}"
    return json.dumps(payload, ensure_ascii=False)[:300]


def get_lead_activity(engine, user: Any, identifier: str, limit: int = 10) -> dict:
    """Return the recent timeline for one authorized lead."""
    limit = max(1, min(int(limit or 10), 25))
    with read_session(engine) as s:
        lead, ambiguous = _resolve_lead(s, user, identifier)
        if ambiguous:
            return {
                "found": False,
                "ambiguous": True,
                "candidates": [_candidate(item) for item in ambiguous],
            }
        if lead is None:
            return {"found": False, "identifier": identifier}
        rows = s.scalars(
            sa.select(Activity)
            .where(Activity.lead_id == lead.id)
            .order_by(Activity.created_at.desc(), Activity.id.desc())
            .limit(limit)
        ).all()
        return {
            "found": True,
            "lead": _candidate(lead),
            "activities": [
                {
                    "type": item.type,
                    "actor": item.actor,
                    "at": _iso(item.created_at),
                    "text": _activity_text(item),
                }
                for item in rows
            ],
            "data_freshness": _iso(utcnow()),
        }


def _conditions(
    user: Any,
    *,
    query: str | None = None,
    label: str | None = None,
    status: str | None = None,
    needs_review: bool | None = None,
    uncontacted: bool = False,
    unassigned: bool = False,
    created_within_days: int | None = None,
    min_score: int | None = None,
) -> list:
    conds = _scope(user)
    if label:
        if label not in LABELS:
            raise ValueError(f"label must be one of: {', '.join(LABELS)}")
        conds.append(Lead.label == label)
    if status:
        if status not in STATUSES:
            raise ValueError(f"status must be one of: {', '.join(STATUSES)}")
        conds.append(Lead.status == status)
    if needs_review is not None:
        conds.append(Lead.needs_review.is_(bool(needs_review)))
    if uncontacted:
        conds.append(Lead.contacted_at.is_(None))
        conds.append(Lead.status.in_(OPEN_STATUSES))
    if unassigned:
        conds.append(Lead.owner_id.is_(None))
    if created_within_days is not None:
        days = max(1, min(int(created_within_days), 3650))
        conds.append(Lead.created_at >= utcnow() - timedelta(days=days))
    if min_score is not None:
        conds.append(Lead.score >= int(min_score))
    q = (query or "").strip()[:MAX_QUERY]
    if q:
        like = [
            Lead.name.contains(q, autoescape=True),
            Lead.city.contains(q, autoescape=True),
            Lead.message.contains(q, autoescape=True),
            Lead.public_id.startswith(q, autoescape=True),
        ]
        digits = "".join(ch for ch in q if ch.isdigit())
        if len(digits) >= 4 and re.fullmatch(r"[+\d\s\-()]+", q):
            like.append(Lead.phone_e164.contains(digits, autoescape=True))
            try:
                like.append(Lead.phone_e164 == normalize_phone(q))
            except (InvalidPhone, ValueError):
                pass
        summary_ids = sa.select(LeadAnalysis.lead_id).where(
            LeadAnalysis.summary.contains(q, autoescape=True)
        )
        like.append(Lead.id.in_(summary_ids))
        conds.append(sa.or_(*like))
    return conds


def count_leads(engine, user: Any, **filters) -> int:
    """Count authorized leads with allow-listed filters."""
    with read_session(engine) as s:
        conds = _conditions(user, **filters)
        return int(s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*conds)) or 0)


def search_leads(
    engine,
    user: Any,
    *,
    query: str | None = None,
    label: str | None = None,
    status: str | None = None,
    needs_review: bool | None = None,
    uncontacted: bool = False,
    unassigned: bool = False,
    created_within_days: int | None = None,
    min_score: int | None = None,
    sort: str = "newest",
    limit: int = 10,
) -> dict:
    """List authorized leads using parameterized, allow-listed filters."""
    limit = max(1, min(int(limit or 10), MAX_LIMIT))
    order = {
        "newest": (Lead.created_at.desc(), Lead.id.desc()),
        "oldest": (Lead.created_at.asc(), Lead.id.asc()),
        "score_desc": (Lead.score.desc().nullslast(), Lead.created_at.desc()),
        "score_asc": (Lead.score.asc().nullslast(), Lead.created_at.desc()),
    }.get(sort, (Lead.created_at.desc(), Lead.id.desc()))
    with read_session(engine) as s:
        try:
            conds = _conditions(
                user,
                query=query,
                label=label,
                status=status,
                needs_review=needs_review,
                uncontacted=uncontacted,
                unassigned=unassigned,
                created_within_days=created_within_days,
                min_score=min_score,
            )
        except (ValueError, PermissionError) as exc:
            return {"found": False, "error": str(exc), "items": [], "total": 0}
        total = int(s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*conds)) or 0)
        rows = s.scalars(sa.select(Lead).where(*conds).order_by(*order).limit(limit)).all()
        return {
            "found": total > 0,
            "total": total,
            "returned": len(rows),
            "limit": limit,
            "items": [
                {
                    **_candidate(item),
                    "needs_review": bool(item.needs_review),
                    "analysis_state": item.analysis_state,
                    "created_at": _iso(item.created_at),
                    "contacted_at": _iso(item.contacted_at),
                    "message_preview": (item.message or "")[:160],
                }
                for item in rows
            ],
            "data_freshness": _iso(utcnow()),
        }


def get_lead_statistics(
    engine,
    user: Any,
    *,
    focus_label: str | None = None,
    focus_status: str | None = None,
    focus_review: bool | None = None,
    focus_uncontacted: bool = False,
    hot_threshold: int = 70,
    warm_threshold: int = 40,
) -> dict:
    """Compute counts from current rows; never asks a language model to guess."""
    with read_session(engine) as s:
        scope = _scope(user)
        total = int(s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*scope)) or 0)
        by_label = {
            (label or "unanalyzed"): int(count)
            for label, count in s.execute(
                sa.select(Lead.label, sa.func.count()).where(*scope).group_by(Lead.label)
            ).all()
        }
        by_status = {
            status: int(count)
            for status, count in s.execute(
                sa.select(Lead.status, sa.func.count()).where(*scope).group_by(Lead.status)
            ).all()
        }
        needs_review = int(
            s.scalar(
                sa.select(sa.func.count()).select_from(Lead).where(*scope, Lead.needs_review.is_(True))
            )
            or 0
        )
        pending = int(
            s.scalar(
                sa.select(sa.func.count()).select_from(Lead).where(
                    *scope, Lead.analysis_state == "pending"
                )
            )
            or 0
        )
        hot_open = int(
            s.scalar(
                sa.select(sa.func.count()).select_from(Lead).where(
                    *scope, Lead.label == "hot", Lead.status.in_(OPEN_STATUSES)
                )
            )
            or 0
        )
        uncontacted = int(
            s.scalar(
                sa.select(sa.func.count()).select_from(Lead).where(
                    *scope, Lead.contacted_at.is_(None), Lead.status.in_(OPEN_STATUSES)
                )
            )
            or 0
        )
        avg_score = s.scalar(sa.select(sa.func.avg(Lead.score)).where(*scope))
        recent = int(
            s.scalar(
                sa.select(sa.func.count()).select_from(Lead).where(
                    *scope, Lead.created_at >= utcnow() - timedelta(days=7)
                )
            )
            or 0
        )
        focus_total = None
        focus_conds: list = []
        if focus_label or focus_status or focus_review is not None or focus_uncontacted:
            try:
                focus_conds = _conditions(
                    user,
                    label=focus_label,
                    status=focus_status,
                    needs_review=focus_review,
                    uncontacted=focus_uncontacted,
                )
            except (ValueError, PermissionError) as exc:
                return {"found": False, "error": str(exc)}
            focus_total = int(
                s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*focus_conds)) or 0
            )
        return {
            "found": True,
            "total": total,
            "by_label": by_label,
            "by_status": by_status,
            "needs_review": needs_review,
            "pending_analysis": pending,
            "hot_open": hot_open,
            "uncontacted_open": uncontacted,
            "average_score": round(float(avg_score), 1) if avg_score is not None else None,
            "created_last_7_days": recent,
            "focus_total": focus_total,
            "thresholds": {"hot": hot_threshold, "warm": warm_threshold},
            "data_freshness": _iso(utcnow()),
        }


def _safe_error(text: str | None) -> str:
    if not text:
        return ""
    # Do not leak endpoint URLs or long vendor payloads into chat.
    cleaned = re.sub(r"https?://\S+", "[local endpoint]", str(text))
    return cleaned[:240]


def get_workflow_status(engine, user: Any) -> dict:
    """Return job/analysis/outbox health without exposing configuration secrets."""
    is_admin = getattr(user, "role", "") == "admin"
    with read_session(engine) as s:
        scope = _scope(user)
        job_counts = {
            state: int(count)
            for state, count in s.execute(
                sa.select(Job.state, sa.func.count())
                .select_from(Job)
                .join(Lead, Lead.id == Job.lead_id)
                .where(*scope)
                .group_by(Job.state)
            ).all()
        }
        pending = int(
            s.scalar(
                sa.select(sa.func.count()).select_from(Lead).where(
                    *scope, Lead.analysis_state == "pending"
                )
            )
            or 0
        )
        oldest_pending = s.scalar(
            sa.select(sa.func.min(Lead.created_at)).where(
                *scope, Lead.analysis_state == "pending"
            )
        )
        failed = s.execute(
            sa.select(Job.last_error, Lead.public_id)
            .select_from(Job)
            .join(Lead, Lead.id == Job.lead_id)
            .where(*scope, Job.state == "failed")
            .order_by(Job.id.desc())
            .limit(5)
        ).all()
        result = {
            "found": True,
            "scope": "all leads" if is_admin else "your leads",
            "jobs": job_counts,
            "pending_analysis": pending,
            "oldest_pending_at": _iso(oldest_pending),
            "recent_failures": [
                {"lead": public_id, "error": _safe_error(error)} for error, public_id in failed
            ],
            "data_freshness": _iso(utcnow()),
        }
        if is_admin:
            result["outbox"] = {
                status: int(count)
                for status, count in s.execute(
                    sa.select(WebhookEvent.status, sa.func.count()).group_by(WebhookEvent.status)
                ).all()
            }
        return result


def get_recent_activity(engine, user: Any, limit: int = 10) -> dict:
    """Return recent timeline entries across authorized leads."""
    limit = max(1, min(int(limit or 10), 25))
    with read_session(engine) as s:
        rows = s.execute(
            sa.select(Activity, Lead)
            .join(Lead, Lead.id == Activity.lead_id)
            .where(*_scope(user))
            .order_by(Activity.created_at.desc(), Activity.id.desc())
            .limit(limit)
        ).all()
        return {
            "found": bool(rows),
            "items": [
                {
                    "lead": {
                        "public_id": lead.public_id,
                        "name": lead.name,
                        "label": lead.label,
                        "score": lead.score,
                        "status": lead.status,
                    },
                    "type": activity.type,
                    "actor": activity.actor,
                    "at": _iso(activity.created_at),
                    "text": _activity_text(activity),
                }
                for activity, lead in rows
            ],
            "data_freshness": _iso(utcnow()),
        }
