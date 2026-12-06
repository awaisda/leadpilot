"""The one place that decides who can see and change a lead.

Admin: everything. Installer: own leads plus the unassigned pool; the pool is read-only until claimed.
"""
from __future__ import annotations

import sqlalchemy as sa

from ..db import Lead


def is_admin(user) -> bool:
    return getattr(user, "role", "") == "admin"


def visible(user) -> list:
    """SQL conditions limiting a Lead query to what `user` may see."""
    if is_admin(user):
        return []
    uid = getattr(user, "id", None)
    if uid is None:
        return [sa.false()]
    return [sa.or_(Lead.owner_id == uid, Lead.owner_id.is_(None))]


def can_view(user, lead: Lead) -> bool:
    return is_admin(user) or lead.owner_id is None or lead.owner_id == user.id


def can_edit(user, lead: Lead) -> bool:
    return is_admin(user) or lead.owner_id == user.id
