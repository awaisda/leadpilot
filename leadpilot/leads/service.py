"""Intake: validate -> normalise phone -> ONE transaction (lead + job) -> dedup via partial unique index."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..db import (
    OPEN_STATUSES,
    OPEN_WHERE,
    Activity,
    Job,
    Lead,
    new_tracking_code,
    new_uuid,
    read_session,
    utcnow,
    write_session,
)
from ..phone import normalize_phone
from ..schemas import LeadIn

PHONE_LIMIT_PER_HOUR = 3


class RateLimited(Exception):
    pass


@dataclass
class CreateResult:
    status: str  # created | duplicate | received
    public_id: str | None
    lead_id: int
    tracking_code: str | None = None


def _recent_for_phone(engine, e164: str, since: datetime) -> int:
    with read_session(engine) as s:
        leads = s.scalar(sa.select(sa.func.count()).select_from(Lead).where(Lead.phone_e164 == e164, Lead.created_at >= since)) or 0
        inq = s.scalar(sa.select(sa.func.count()).select_from(Activity).join(Lead, Lead.id == Activity.lead_id)
                       .where(Lead.phone_e164 == e164, Activity.type == "inquiry_added", Activity.created_at >= since)) or 0
    return leads + inq


def create_lead(engine, data: LeadIn, *, source: str = "api", now: datetime | None = None,
                owner_id: int | None = None, public: bool = False) -> CreateResult:
    """public=True is anonymous intake: a repeat enquiry is noted, but no id is ever returned for it."""
    now = now or utcnow()
    e164 = normalize_phone(data.phone)  # raises InvalidPhone
    if _recent_for_phone(engine, e164, now - timedelta(hours=1)) >= PHONE_LIMIT_PER_HOUR:
        raise RateLimited("too many enquiries from this phone number")
    values = dict(name=data.name, phone_e164=e164, email=data.email, city=data.city, property_type=data.property_type,
                  bill_band=data.bill_band, message=data.message, consent_at=now, source=source, status="new",
                  analysis_state="pending", needs_review=False, created_at=now,
                  public_id=new_uuid(), owner_id=owner_id, tracking_code=new_tracking_code())
    with write_session(engine) as s:
        stmt = (sqlite_insert(Lead).values(**values)
                .on_conflict_do_nothing(index_elements=["phone_e164"], index_where=OPEN_WHERE)
                .returning(Lead.id, Lead.public_id))
        row = s.execute(stmt).first()
        if row is None:  # an open lead already uses this number
            existing = s.scalar(sa.select(Lead).where(Lead.phone_e164 == e164, Lead.status.in_(OPEN_STATUSES)))
            if existing is None:
                return CreateResult("received", None, 0)
            if existing.owner_id != owner_id and not public:
                # Never append another owner's enquiry, and never reveal their public id.
                return CreateResult("received", None, existing.id)
            s.add(Activity(lead_id=existing.id, type="inquiry_added", actor="system",
                           payload={"message": data.message[:500]}, created_at=now))
            if public:
                return CreateResult("received", None, existing.id)
            return CreateResult("duplicate", existing.public_id, existing.id)
        lead_id, public_id = row
        s.add(Job(kind="analyze", lead_id=lead_id, state="queued", run_after=0.0))
        s.add(Activity(lead_id=lead_id, type="created", actor="system", payload={"source": source}, created_at=now))
        return CreateResult("created", public_id, lead_id, values["tracking_code"])
