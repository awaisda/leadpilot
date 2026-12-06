"""Anonymous pages: order form, tracking, JSON intake."""
from __future__ import annotations

import os
import uuid

import sqlalchemy as sa
from flask import jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user
from pydantic import ValidationError

from ..db import Lead, User, read_session, write_session
from ..leads.assign import notify, pick_installer, set_owner
from ..leads.service import RateLimited, create_lead
from ..phone import InvalidPhone
from ..schemas import LeadIn
from .common import lp

FORM_FIELDS = ("name", "phone", "email", "city", "property_type", "bill_band", "message", "website")
STAGES = ("Received", "Contacted", "Site visit", "Quoted", "Done")


def _errors(e: ValidationError) -> dict:
    return {str(x["loc"][-1]) if x["loc"] else "body": str(x["msg"]).removeprefix("Value error, ") for x in e.errors()}


def _auto_assign(lead_id: int, city: str | None) -> None:
    """Named default owner, else the least-busy installer in that city, else the pool."""
    default = os.getenv("LEADPILOT_DEFAULT_OWNER_EMAIL", "").strip().lower()
    with write_session(lp().engine) as s:
        lead = s.get(Lead, lead_id)
        owner = s.scalar(sa.select(User.id).where(User.email == default)) if default else None
        owner = owner or pick_installer(s, city)
        if owner:
            set_owner(s, lead, owner, by="system")
        notify(s, None, f"New enquiry: {lead.name}", lead)


def intake(data: dict, source: str, owner_id: int | None = None):
    """Shared by the API, the public form and the staff form. owner_id=None means anonymous.

    Returns (body, http_status).
    """
    try:
        lead_in = LeadIn.model_validate(data)
    except ValidationError as e:
        return {"errors": _errors(e)}, 400
    if lead_in.website:  # honeypot: pretend success, store nothing
        return {"status": "created", "lead_id": str(uuid.uuid4())}, 201
    try:
        res = create_lead(lp().engine, lead_in, source=source, owner_id=owner_id, public=owner_id is None)
    except InvalidPhone as e:
        return {"errors": {"phone": str(e)}}, 400
    except RateLimited:
        return {"error": "too many enquiries from this phone number; please try again later"}, 429
    if res.status == "received":
        return {"status": "received"}, 200
    out = {"status": res.status, "lead_id": res.public_id}
    if res.status != "created":
        return out, 200
    if owner_id is None:
        _auto_assign(res.lead_id, lead_in.city)
        out["tracking_code"] = res.tracking_code
    return out, 201


def stage_of(lead: Lead) -> int:
    if lead.status in ("won", "lost"):
        return 4
    if lead.status == "quoted":
        return 3
    if lead.visit_at:
        return 2
    return 1 if lead.status == "contacted" else 0


def register(app, limiter, csrf):
    @app.post("/api/v1/leads", endpoint="api_leads_v1")
    @app.post("/api/leads")
    @csrf.exempt
    @limiter.limit("5 per minute;30 per hour")
    def api_leads():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="JSON object expected"), 400
        body, code = intake(data, "api")
        return jsonify(body), code

    @app.route("/apply", methods=["GET", "POST"])
    @csrf.exempt
    @limiter.limit("5 per minute;30 per hour", methods=["POST"])
    def apply():
        if request.method == "GET":
            sent = request.args.get("sent")
            return render_template("apply.html", sent=sent, code=session.get("tracking") if sent else None,
                                   errors={}, form={})
        form = {k: request.form.get(k, "") for k in FORM_FIELDS}
        data = {**form, "consent": request.form.get("consent") == "on"}
        owner_id = current_user.id if current_user.is_authenticated else None
        body, status = intake(data, "form", owner_id=owner_id)
        if status >= 400:
            errors = {"phone": body["error"]} if status == 429 else body["errors"]
            return render_template("apply.html", sent=None, code=None, errors=errors, form=form), status
        session["tracking"] = body.get("tracking_code")  # kept out of the URL and server logs
        return redirect(url_for("apply", sent=1))

    @app.route("/track", methods=["GET", "POST"])
    @csrf.exempt
    @limiter.limit("10 per minute;60 per hour", methods=["POST"])
    def track():
        result = error = None
        code = request.form.get("code", "").strip().upper()
        if request.method == "POST":
            last4 = "".join(ch for ch in request.form.get("phone4", "") if ch.isdigit())
            with read_session(lp().engine) as s:
                lead = s.scalar(sa.select(Lead).where(Lead.tracking_code == code)) if code else None
            if lead and len(last4) == 4 and lead.phone_e164.endswith(last4):
                result = {"name": lead.name.split()[0], "city": lead.city, "stage": stage_of(lead),
                          "visit_at": lead.visit_at, "created_at": lead.created_at}
            else:
                error = "No order matches that code and phone number."
        return render_template("track.html", result=result, error=error, code=code, stages=STAGES), (404 if error else 200)
