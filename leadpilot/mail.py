"""Email over SMTP (Gmail by default). Off until SMTP_USER and SMTP_PASSWORD are set in .env.

The worker calls send_due(): customer confirmation and status updates, and new-lead and
missed-contact alerts for the office. An `email_sent` activity marks what already went out, so nothing is sent twice.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage

import sqlalchemy as sa

from .db import Activity, Lead, read_session, utcnow, write_session

log = logging.getLogger("leadpilot.mail")

# reserved or local domains: demo data must never be mailed
FAKE_DOMAINS = (".test", ".example", ".local", ".invalid", ".localhost", "@example.com", "@example.org", "@example.net", "@test.com")
STATUS_TEXT = {
    "contacted": "Our installer has picked up your request.",
    "quoted": "Your quotation is ready. The installer will share the details with you.",
    "won": "Thank you for your order. We will arrange the installation date with you.",
}


def configured(settings) -> bool:
    return bool(settings.smtp_user and settings.smtp_password)


def send(settings, to: str, subject: str, text: str) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"] = settings.smtp_user, to
    msg["Subject"] = " ".join(subject.split())
    msg.set_content(text)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)


def _real(address: str | None) -> bool:
    return bool(address) and "@" in address and not address.lower().endswith(FAKE_DOMAINS)


def _customer(settings, lead, key: str) -> tuple[str, str]:
    first = (lead.name or "").split(" ")[0] or "there"
    if key == "received":
        body = "We have your solar enquiry and will call you soon."
        subject = "We received your solar enquiry"
    else:
        body = STATUS_TEXT[key]
        subject = "Update on your solar enquiry"
    return subject, (f"Assalam-o-alaikum {first},\n\n{body}\n\nTracking code: {lead.tracking_code}\n"
                     f"Check status: {settings.base_url}/track\n(you also need the last 4 digits of your phone)\n")


def due(engine, settings, owner_email: str) -> list[tuple]:
    """(lead_id, key, to, subject, text) for everything from the last 24 hours not yet mailed."""
    since = utcnow() - timedelta(hours=24)
    out: list[tuple] = []
    with read_session(engine) as s:
        sent = {(a.lead_id, a.payload.get("key"))
                for a in s.scalars(sa.select(Activity).where(Activity.type == "email_sent"))}
        wanted = [(lead, "received") for lead in s.scalars(sa.select(Lead).where(Lead.created_at >= since))]
        for act in s.scalars(sa.select(Activity).where(Activity.type == "status_change", Activity.created_at >= since)):
            if act.payload.get("to") in STATUS_TEXT:
                wanted.append((s.get(Lead, act.lead_id), act.payload["to"]))
        if _real(owner_email):
            for act in s.scalars(sa.select(Activity).where(Activity.type == "sla_alert", Activity.created_at >= since)):
                lead = s.get(Lead, act.lead_id)
                if (lead.id, "sla") not in sent and lead.status == "new":
                    out.append((lead.id, "sla", owner_email, f"Not contacted yet: hot lead {lead.name}",
                                f"Please call now: {settings.base_url}/leads/{lead.public_id}"))
        for lead, key in wanted:
            if _real(lead.email) and (lead.id, key) not in sent:
                out.append((lead.id, key, lead.email, *_customer(settings, lead, key)))
            if key == "received" and _real(owner_email) and (lead.id, "owner") not in sent:
                out.append((lead.id, "owner", owner_email, f"New enquiry: {lead.name}",
                            f"City: {lead.city or '-'}\n{settings.base_url}/leads/{lead.public_id}\n"))
    return out


def send_due(engine, settings, owner_email: str = "", limit: int = 5) -> int:
    done = 0
    for lead_id, key, to, subject, text in due(engine, settings, owner_email)[:limit]:
        send(settings, to, subject, text)
        with write_session(engine) as s:
            s.add(Activity(lead_id=lead_id, type="email_sent", actor="system", payload={"key": key}))
        done += 1
    return done
