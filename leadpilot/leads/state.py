"""Lead status machine. Illegal moves raise InvalidTransition (HTTP 409)."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..db import Activity, Followup, Lead, utcnow

ALLOWED = {"new": {"contacted", "lost"}, "contacted": {"quoted", "won", "lost"}, "quoted": {"won", "lost"},
           "lost": {"new"}, "won": set()}


class InvalidTransition(Exception):
    pass


class NotPermitted(Exception):
    pass


def allowed_next(status: str, is_admin: bool) -> list[str]:
    return [s for s in sorted(ALLOWED[status]) if not (status == "lost" and s == "new" and not is_admin)]


def transition(session: Session, lead: Lead, to: str, *, is_admin: bool, actor: str = "user",
               now: datetime | None = None) -> None:
    """Caller runs this inside write_session; an open-phone collision on reopen raises IntegrityError (-> 409)."""
    now = now or utcnow()
    frm = lead.status
    if to not in ALLOWED.get(frm, set()):
        raise InvalidTransition(f"cannot move from {frm} to {to}")
    if frm == "lost" and to == "new" and not is_admin:
        raise NotPermitted("only an admin can reopen a lost lead")
    lead.status = to
    if to == "contacted":
        lead.contacted_at = now
        session.add(Followup(lead_id=lead.id, kind="email", due_at=now + timedelta(days=1)))
        session.add(Followup(lead_id=lead.id, kind="call_task", due_at=now + timedelta(days=4)))
    if frm == "contacted" and to != "contacted":
        for f in session.query(Followup).filter(Followup.lead_id == lead.id, Followup.sent_at.is_(None),
                                                Followup.canceled_at.is_(None)):
            f.canceled_at = now
    if to in ("won", "lost"):
        lead.closed_at = now
    if frm == "lost" and to == "new":
        lead.closed_at = None
        lead.escalated_at = None
    session.add(Activity(lead_id=lead.id, type="status_change", actor=actor, payload={"from": frm, "to": to}, created_at=now))
    session.flush()  # surfaces the open-phone unique-index collision here
