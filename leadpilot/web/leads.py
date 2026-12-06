"""Dashboard, lead list, pipeline, lead detail and every action on a lead."""
from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from flask import Response, abort, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from ..db import (
    OPEN_STATUSES,
    Activity,
    Lead,
    LeadAnalysis,
    LeadScore,
    User,
    read_session,
    utcnow,
    write_session,
)
from ..leads.access import can_edit, visible
from ..leads.assign import audit, set_owner
from ..leads.state import InvalidTransition, NotPermitted, allowed_next, transition
from ..phone import InvalidPhone, normalize_phone
from .common import PKT, admin_required, load_lead, lp
from .public import FORM_FIELDS, intake

PER_PAGE = 25
PIPELINE = ("new", "contacted", "quoted", "won", "lost")


def _text_condition(engine, q: str):
    if len(q) >= 3:  # the trigram index needs 3 characters
        match = '"' + q.replace('"', '""') + '"'
        fts = sa.text("SELECT rowid FROM leads_fts WHERE leads_fts MATCH :m").bindparams(m=match)
        like = [Lead.id.in_(fts.columns(sa.column("rowid")))]
    else:
        like = [Lead.name.contains(q, autoescape=True), Lead.city.contains(q, autoescape=True),
                Lead.message.contains(q, autoescape=True)]
    digits = "".join(ch for ch in q if ch.isdigit())
    if digits:
        like.append(Lead.phone_e164.contains(digits, autoescape=True))
    try:
        like.append(Lead.phone_e164 == normalize_phone(q))
    except (InvalidPhone, ValueError):
        pass
    like.append(Lead.id.in_(sa.select(LeadAnalysis.lead_id).where(LeadAnalysis.summary.contains(q, autoescape=True))))
    from ..search import is_search_enabled, search_similar_leads
    if is_search_enabled(engine):
        similar = search_similar_leads(engine, q, None, limit=20)  # the visibility condition still applies
        if similar:
            like.append(Lead.id.in_([item["id"] for item in similar]))
    return sa.or_(*like)


def lead_filters(engine):
    """(conditions without the owner tab, conditions with it) for the current request."""
    a = request.args
    conds = list(visible(current_user))
    for key, column in (("status", Lead.status), ("label", Lead.label), ("source", Lead.source)):
        if a.get(key):
            conds.append(column == a[key])
    if a.get("review") == "1":
        conds.append(Lead.needs_review.is_(True))
    if a.get("score_min", type=int) is not None:
        conds.append(Lead.score >= a.get("score_min", type=int))
    if a.get("score_max", type=int) is not None:
        conds.append(Lead.score <= a.get("score_max", type=int))
    for key, json_path in (("intent", "$.intent"), ("urgency", "$.urgency"), ("property", "$.property_type")):
        if a.get(key):
            conds.append(Lead.id.in_(sa.select(LeadAnalysis.lead_id).where(
                sa.func.json_extract(LeadAnalysis.extraction, json_path) == a[key])))
    q = a.get("q", "").strip()
    if q:
        conds.append(_text_condition(engine, q))
    for key in ("from", "to"):
        if a.get(key):
            try:
                d = datetime.fromisoformat(a[key]).replace(tzinfo=PKT).astimezone(UTC)
                conds.append(Lead.created_at >= d if key == "from" else Lead.created_at < d + timedelta(days=1))
            except ValueError:
                pass
    base = list(conds)
    owner = a.get("owner", "")
    if owner == "unassigned":
        conds.append(Lead.owner_id.is_(None))
    elif owner == "me":
        conds.append(Lead.owner_id == current_user.id)
    elif owner.isdigit():
        conds.append(Lead.owner_id == int(owner))
    return base, conds


def leads_context(engine) -> dict:
    a = request.args
    base, conds = lead_filters(engine)
    sort = a.get("sort", "newest")
    order = {
        "newest": Lead.created_at.desc(), "oldest": Lead.created_at.asc(), "sla": Lead.created_at.asc(),
        "score_desc": Lead.score.desc().nullslast(), "score_asc": Lead.score.asc().nullslast(),
    }.get(sort, Lead.created_at.desc())
    per_page = a.get("per_page", type=int)
    per_page = per_page if per_page in (25, 50, 100) else PER_PAGE
    page = max(1, a.get("page", 1, type=int))
    with read_session(engine) as s:
        count = lambda *w: s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*w)) or 0  # noqa: E731
        total = count(*conds)
        counts = {"all": count(*base), "me": count(*base, Lead.owner_id == current_user.id),
                  "unassigned": count(*base, Lead.owner_id.is_(None))}
        rows = s.scalars(sa.select(Lead).options(joinedload(Lead.owner)).where(*conds).order_by(order)
                         .limit(per_page).offset((page - 1) * per_page)).all()
    qargs = {k: v for k, v in a.items() if k != "page"}
    return dict(rows=rows, total=total, page=page, pages=max(1, -(-total // per_page)), per_page=per_page,
                args=a, sort=sort, qargs=qargs,
                qargs_no_owner={k: v for k, v in qargs.items() if k != "owner"}, counts=counts)


def dashboard_data(engine, user) -> dict:
    now = utcnow()
    local = now.astimezone(PKT)
    day0 = datetime(local.year, local.month, local.day, tzinfo=PKT).astimezone(UTC)
    month0 = datetime(local.year, local.month, 1, tzinfo=PKT).astimezone(UTC)
    mine = visible(user)
    n = lambda *w: sa.func.coalesce(sa.func.sum(sa.case((sa.and_(*w), 1), else_=0)), 0)  # noqa: E731
    with read_session(engine) as s:
        row = s.execute(sa.select(
            n(Lead.created_at >= day0).label("new_today"),
            n(Lead.label == "hot", Lead.status.in_(OPEN_STATUSES)).label("hot_open"),
            n(Lead.status == "won", Lead.closed_at >= month0).label("won_month"),
            n(Lead.status == "lost", Lead.closed_at >= month0).label("lost_month"),
            n(Lead.analysis_state == "pending").label("pending"),
        ).where(*mine)).one()
        by_status = dict(s.execute(sa.select(Lead.status, sa.func.count()).where(*mine).group_by(Lead.status)).all())
        week = s.scalars(sa.select(Lead.created_at).where(*mine, Lead.created_at >= day0 - timedelta(days=6))).all()
        call_now = s.scalars(sa.select(Lead).options(joinedload(Lead.owner))
                             .where(*mine, Lead.status == "new", Lead.analysis_state == "done")
                             .order_by(Lead.score.desc(), Lead.created_at).limit(6)).all()
        visits = s.scalars(sa.select(Lead).where(*mine, Lead.visit_at >= day0, Lead.status.in_(OPEN_STATUSES))
                           .order_by(Lead.visit_at).limit(5)).all()
    days = [day0 + timedelta(days=i - 6) for i in range(7)]
    counts = [sum(d <= c < d + timedelta(days=1) for c in week) for d in days]
    top = max(counts) or 1
    chart = [{"day": d.astimezone(PKT).strftime("%a"), "n": c, "h": round(c / top * 90)}
             for d, c in zip(days, counts, strict=True)]
    return {"kpi": dict(row._mapping), "by_status": by_status, "chart": chart, "call_now": call_now, "visits": visits}


def _csv_safe(value) -> str:
    """Stop spreadsheet formula injection from customer-typed text."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def register(app, ui, limiter):
    @ui.get("/dashboard")
    @login_required
    def dashboard():
        return render_template("dashboard.html", **dashboard_data(lp().engine, current_user))

    @ui.route("/leads", methods=["GET", "POST"])
    @login_required
    def leads():
        engine = lp().engine
        if request.method == "POST":  # staff adds a lead by hand
            form = {k: request.form.get(k, "") for k in FORM_FIELDS}
            data = {**form, "consent": request.form.get("consent") == "on"}
            body, code = intake(data, "form", owner_id=current_user.id)
            if code >= 400:
                errors = body.get("errors") or {"phone": body.get("error")}
                return render_template("leads.html", **leads_context(engine), submit_errors=errors, submit_form=form), code
            return redirect(url_for("ui.leads", submitted=1))
        return render_template("leads.html", **leads_context(engine), submit_errors={}, submit_form={})

    @ui.get("/leads/export.csv")
    @login_required
    def leads_export():
        engine = lp().engine
        _, conds = lead_filters(engine)
        with read_session(engine) as s:
            rows = s.scalars(sa.select(Lead).options(joinedload(Lead.owner)).where(*conds)
                             .order_by(Lead.created_at.desc()).limit(5000)).all()
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["name", "phone", "city", "status", "label", "score", "installer", "received"])
        for r in rows:
            w.writerow([_csv_safe(v) for v in (r.name, r.phone_e164, r.city, r.status, r.label, r.score,
                                               r.owner.email if r.owner else "", r.created_at.isoformat())])
        with write_session(engine) as s:
            audit(s, current_user, "export_csv", f"{len(rows)} rows")
        return Response("﻿" + out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=leads.csv"})

    @ui.get("/pipeline")
    @login_required
    def pipeline():
        with read_session(lp().engine) as s:
            columns = {st: s.scalars(sa.select(Lead).options(joinedload(Lead.owner))
                                     .where(*visible(current_user), Lead.status == st)
                                     .order_by(Lead.score.desc().nullslast(), Lead.created_at.desc()).limit(30)).all()
                       for st in PIPELINE}
        return render_template("pipeline.html", columns=columns,
                               moves={st: allowed_next(st, current_user.role == "admin") for st in PIPELINE})

    @ui.get("/leads/<pid>/row")
    @login_required
    def lead_row(pid):
        with read_session(lp().engine) as s:
            lead = load_lead(s, pid)
        return render_template("_row.html", r=lead)

    def detail(pid, error=None, code=200):
        with read_session(lp().engine) as s:
            lead = load_lead(s, pid)
            an = s.scalar(sa.select(LeadAnalysis).where(LeadAnalysis.lead_id == lead.id))
            sc = s.scalar(sa.select(LeadScore).where(LeadScore.lead_id == lead.id))
            acts = s.scalars(sa.select(Activity).where(Activity.lead_id == lead.id)
                             .order_by(Activity.created_at.desc(), Activity.id.desc())).all()
            installers = s.scalars(sa.select(User).where(User.active.is_(True)).order_by(User.name)).all()
        return render_template("lead.html", lead=lead, an=an, sc=sc, acts=acts, error=error, installers=installers,
                               editable=can_edit(current_user, lead),
                               nxt=allowed_next(lead.status, current_user.role == "admin")), code

    @ui.get("/leads/<pid>")
    @login_required
    def lead_detail(pid):
        return detail(pid)

    @ui.post("/leads/<pid>/claim")
    @login_required
    def lead_claim(pid):
        with write_session(lp().engine) as s:  # IMMEDIATE: two installers cannot both win
            lead = load_lead(s, pid)
            if lead.owner_id is None:
                set_owner(s, lead, current_user.id, by=current_user.email)
                audit(s, current_user, "claim", lead.public_id)
        return redirect(url_for("ui.lead_detail", pid=pid))

    @ui.post("/leads/<pid>/status")
    @login_required
    def lead_status(pid):
        to = request.form.get("to", "")
        try:
            with write_session(lp().engine) as s:
                lead = load_lead(s, pid, edit=True)
                transition(s, lead, to, is_admin=current_user.role == "admin")
                audit(s, current_user, "status", f"{lead.public_id} -> {to}")
        except InvalidTransition as e:
            return detail(pid, str(e), 409)
        except NotPermitted as e:
            return detail(pid, str(e), 403)
        except IntegrityError:
            return detail(pid, "Another open lead already uses this phone number.", 409)
        if request.form.get("back") == "pipeline":
            return redirect(url_for("ui.pipeline"))
        return redirect(url_for("ui.lead_detail", pid=pid))

    @ui.post("/leads/<pid>/plan")
    @login_required
    def lead_plan(pid):
        """Site visit time and quoted amount."""
        visit_raw = request.form.get("visit_at", "").strip()
        quote_raw = request.form.get("quote_amount", "").strip()
        try:
            visit = datetime.fromisoformat(visit_raw).replace(tzinfo=PKT).astimezone(UTC) if visit_raw else None
            quote = int(quote_raw) if quote_raw else None
            if quote is not None and not 0 <= quote <= 1_000_000_000:
                raise ValueError
        except ValueError:
            return detail(pid, "Enter a valid visit time and a quote in rupees.", 400)
        with write_session(lp().engine) as s:
            lead = load_lead(s, pid, edit=True)
            lead.visit_at, lead.quote_amount = visit, quote
            s.add(Activity(lead_id=lead.id, type="plan_updated", actor="user", payload={"by": current_user.email}))
        return redirect(url_for("ui.lead_detail", pid=pid))

    @ui.post("/leads/<pid>/note")
    @login_required
    def lead_note(pid):
        text = request.form.get("text", "").strip()[:1000]
        with write_session(lp().engine) as s:
            lead = load_lead(s, pid, edit=True)
            if text:
                s.add(Activity(lead_id=lead.id, type="note", actor="user",
                               payload={"text": text, "by": current_user.email}))
        return redirect(url_for("ui.lead_detail", pid=pid))

    @ui.post("/leads/<pid>/delete")
    @admin_required
    def lead_delete(pid):
        from ..search import remove_lead_index
        with write_session(lp().engine) as s:
            lead = load_lead(s, pid)
            lid = lead.id
            audit(s, current_user, "lead_delete", lead.public_id)
            s.delete(lead)
        remove_lead_index(lp().engine, lid)
        return redirect(url_for("ui.leads"))

    @ui.post("/admin/leads/<pid>/reassign")
    @admin_required
    def admin_lead_reassign(pid):
        new_owner = request.form.get("owner_id", type=int)
        with write_session(lp().engine) as s:
            lead = load_lead(s, pid)
            if new_owner is not None:
                user = s.get(User, new_owner)
                if user is None or not user.active:
                    abort(400, "Choose an active user.")
            set_owner(s, lead, new_owner, by=current_user.email)
            audit(s, current_user, "assign", f"{lead.public_id} -> {new_owner}")
        return redirect(url_for("ui.lead_detail", pid=pid))
