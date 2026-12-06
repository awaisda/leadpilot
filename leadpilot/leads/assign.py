"""Assignment, in-app notifications and the audit trail. Callers run these inside write_session."""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.orm import Session

from ..db import OPEN_STATUSES, Activity, AuditLog, Lead, Notification, User


def pick_installer(s: Session, city: str | None) -> int | None:
    """Active installer in the lead's city with the fewest open leads; None means the pool."""
    if not (city or "").strip():
        return None
    load = (sa.select(sa.func.count()).select_from(Lead)
            .where(Lead.owner_id == User.id, Lead.status.in_(OPEN_STATUSES)).scalar_subquery())
    return s.scalar(sa.select(User.id).where(User.role == "user", User.active.is_(True),
                                             sa.func.lower(User.city) == city.strip().lower())
                    .order_by(load, User.id).limit(1))


def notify(s: Session, user_id: int | None, text: str, lead: Lead | None = None) -> None:
    """user_id None means every active admin."""
    ids = [user_id] if user_id else s.scalars(
        sa.select(User.id).where(User.role == "admin", User.active.is_(True))).all()
    for uid in ids:
        s.add(Notification(user_id=uid, text=text[:200], lead_public_id=lead.public_id if lead else None))


def set_owner(s: Session, lead: Lead, owner_id: int | None, *, by: str) -> None:
    lead.owner_id = owner_id
    s.add(Activity(lead_id=lead.id, type="assigned", actor="user" if by != "system" else "system",
                   payload={"owner_id": owner_id, "by": by}))
    if owner_id:
        notify(s, owner_id, f"New lead assigned to you: {lead.name}", lead)


def audit(s: Session, user, action: str, detail: str = "") -> None:
    s.add(AuditLog(user_id=getattr(user, "id", None), action=action[:40], detail=detail[:300]))
