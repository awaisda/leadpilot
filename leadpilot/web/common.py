"""Helpers shared by the web modules."""
from __future__ import annotations

from datetime import datetime
from functools import wraps
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from flask import abort, current_app
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload

from ..db import Lead, Notification, read_session
from ..leads.access import can_edit, can_view

PKT = ZoneInfo("Asia/Karachi")
MIN_PASSWORD_LEN = 10


def lp():
    return current_app.extensions["lp"]


def admin_required(fn):
    @wraps(fn)
    @login_required
    def inner(*a, **kw):
        if current_user.role != "admin":
            abort(403)
        return fn(*a, **kw)
    return inner


def load_lead(session, public_id: str, *, edit: bool = False) -> Lead:
    """404 for leads the user may not see (so ids are not confirmed), 403 for read-only ones."""
    lead = session.scalar(sa.select(Lead).options(joinedload(Lead.owner)).where(Lead.public_id == public_id))
    if lead is None or not can_view(current_user, lead):
        abort(404)
    if edit and not can_edit(current_user, lead):
        abort(403)
    return lead


def register_template_helpers(app) -> None:
    @app.template_filter("pkt")
    def pkt(dt: datetime | None, fmt: str = "%d %b, %H:%M") -> str:
        return dt.astimezone(PKT).strftime(fmt) if dt else "-"

    @app.template_filter("words")
    def words(s: str | None) -> str:
        return (s or "").replace("_", " ")

    @app.context_processor
    def context():
        unread = 0
        if current_user and current_user.is_authenticated:
            with read_session(lp().engine) as s:
                unread = s.scalar(sa.select(sa.func.count()).select_from(Notification).where(
                    Notification.user_id == current_user.id, Notification.read_at.is_(None))) or 0
        return {"app_name": "LeadPilot", "unread": unread}
