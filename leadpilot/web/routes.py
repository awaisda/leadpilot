"""Public intake + staff dashboard + admin panel + chat."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from functools import wraps
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from werkzeug.security import check_password_hash, generate_password_hash

from ..ai.chat import answer_with_context
from ..db import (
    Activity,
    AppSetting,
    ChatMessage,
    Job,
    Lead,
    LeadAnalysis,
    LeadScore,
    User,
    WebhookEvent,
    read_session,
    utcnow,
    write_session,
)
from ..jobs.worker import app_settings
from ..leads.service import RateLimited, create_lead
from ..leads.state import InvalidTransition, NotPermitted, allowed_next, transition
from ..phone import InvalidPhone
from ..schemas import LeadIn

PKT = ZoneInfo("Asia/Karachi")
PER_PAGE = 25
MIN_PASSWORD_LEN = 10


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _lp():
    return current_app.extensions["lp"]


def _safe_next(nxt: str) -> str:
    """Return nxt only if it is a safe relative URL on this site."""
    if nxt and nxt.startswith("/") and not nxt.startswith("//"):
        parsed = urlparse(nxt)
        if not parsed.scheme and not parsed.netloc:
            return nxt
    return ""


def _role_home() -> str:
    """URL for the user's home page based on role."""
    if current_user.role == "admin":
        return url_for("ui.admin_overview")
    return url_for("ui.leads")

def _get_default_owner_id(engine) -> int | None:
    import os

    import sqlalchemy as sa

    from leadpilot.db import User, read_session
    default_email = os.getenv("LEADPILOT_DEFAULT_OWNER_EMAIL", "").strip().lower()
    with read_session(engine) as s:
        if default_email:
            uid = s.scalar(sa.select(User.id).where(User.email == default_email))
            if uid: return uid
        return s.scalar(sa.select(User.id).where(User.role == "admin").order_by(User.id).limit(1))


# ---------------------------------------------------------------------------
# decorators
# ---------------------------------------------------------------------------

def admin_required(fn):
    @wraps(fn)
    @login_required
    def inner(*a, **kw):
        if current_user.role != "admin":
            abort(403)
        return fn(*a, **kw)
    return inner


def _errors(e: ValidationError) -> dict:
    return {str(x["loc"][-1]) if x["loc"] else "body": str(x["msg"]).removeprefix("Value error, ") for x in e.errors()}


def _intake(data: dict, source: str, owner_id: int | None = None):
    """Shared by the JSON API and the public form. Returns (body, http_status)."""
    try:
        lead_in = LeadIn.model_validate(data)
    except ValidationError as e:
        return {"errors": _errors(e)}, 400
    if lead_in.website:  # honeypot: pretend success, store nothing
        return {"status": "created", "lead_id": str(uuid.uuid4())}, 201
    try:
        res = create_lead(_lp().engine, lead_in, source=source, owner_id=owner_id)
    except InvalidPhone as e:
        return {"errors": {"phone": str(e)}}, 400
    except RateLimited:
        return {"error": "too many enquiries from this phone number; please try again later"}, 429
        
    if res.status == "received":
        return {"status": "received"}, 200
    out = {"status": res.status, "lead_id": res.public_id}
    if res.status == "created" and lead_in.message:
        from ..search import search_similar_leads
        similar = search_similar_leads(_lp().engine, lead_in.message, owner_id, limit=3)
        # exclude the lead itself just in case
        similar = [s for s in similar if s["public_id"] != res.public_id]
        if similar:
            out["possible_duplicate"] = True
            
    return out, (201 if res.status == "created" else 200)


def _check_lead_access(lead: Lead) -> None:
    """All authenticated users (admins and installers) can view leads."""
    return


# ---------------------------------------------------------------------------
# register
# ---------------------------------------------------------------------------

def register(app, limiter, csrf):
    ui = Blueprint("ui", __name__)

    @app.template_filter("pkt")
    def pkt(dt: datetime | None, fmt: str = "%d %b, %H:%M") -> str:
        return dt.astimezone(PKT).strftime(fmt) if dt else "-"

    @app.template_filter("words")
    def words(s: str | None) -> str:
        return (s or "").replace("_", " ")

    @app.context_processor
    def _ctx():
        return {"app_name": "LeadPilot"}

    # ── public ──────────────────────────────────────────────────────────────

    @app.post("/api/leads")
    @csrf.exempt
    @limiter.limit("5 per minute;30 per hour")
    def api_leads():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="JSON object expected"), 400
        owner_id = _get_default_owner_id(_lp().engine)
        body, code = _intake(data, "api", owner_id=owner_id)
        return jsonify(body), code

    @app.route("/apply", methods=["GET", "POST"])
    @csrf.exempt
    @limiter.limit("5 per minute;30 per hour", methods=["POST"])
    def apply():
        if request.method == "GET":
            return render_template("apply.html", sent=request.args.get("sent"), errors={}, form={})
        form = {k: request.form.get(k, "") for k in ("name", "phone", "email", "city", "property_type", "bill_band", "message", "website")}
        data = {**form, "consent": request.form.get("consent") == "on"}
        owner_id = current_user.id if current_user.is_authenticated else _get_default_owner_id(_lp().engine)
        body, code = _intake(data, "form", owner_id=owner_id)
        is_home = request.form.get("origin") == "home"
        if code == 429:
            err_tpl = "landing.html" if is_home else "apply.html"
            return render_template(err_tpl, sent=None, errors={"phone": body["error"]}, form=form), 429
        if code >= 400:
            err_tpl = "landing.html" if is_home else "apply.html"
            return render_template(err_tpl, sent=None, errors=body["errors"], form=form), code
        if is_home:
            return redirect(url_for("ui.index", sent=1) + "#apply")
        return redirect(url_for("apply", sent=1))

    # ── auth ─────────────────────────────────────────────────────────────────

    @ui.route("/login", methods=["GET", "POST"])
    @limiter.limit("10 per minute", methods=["POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(_role_home())
        err = None
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            with read_session(_lp().engine) as s:
                user = s.scalar(sa.select(User).where(User.email == email))
            if user and not user.active:
                err = "This account has been disabled. Contact your administrator."
            elif user and check_password_hash(user.password_hash, request.form.get("password", "")):
                login_user(user, remember=False)
                nxt = _safe_next(request.args.get("next", ""))
                return redirect(nxt or _role_home())
            else:
                err = "Email or password is incorrect."
        return render_template("login.html", error=err), (401 if err else 200)

    @ui.route("/signup", methods=["GET", "POST"])
    @limiter.limit("5 per minute", methods=["POST"])
    def signup():
        if current_user.is_authenticated:
            return redirect(_role_home())
        err = None
        form = {}
        if request.method == "POST":
            form = {k: request.form.get(k, "").strip() for k in ("name", "email", "password", "confirm")}
            name = form["name"]
            email = form["email"].lower()
            pw = form["password"]
            confirm = form["confirm"]
            if not name:
                err = "Name is required."
            elif not email or "@" not in email:
                err = "A valid email is required."
            elif len(pw) < MIN_PASSWORD_LEN:
                err = f"Password must be at least {MIN_PASSWORD_LEN} characters."
            elif pw != confirm:
                err = "Passwords do not match."
            else:
                try:
                    with write_session(_lp().engine) as s:
                        user = User(email=email, name=name,
                                    password_hash=generate_password_hash(pw),
                                    role="user", active=True)
                        s.add(user)
                except IntegrityError:
                    err = "An account with this email already exists."
            if not err:
                with read_session(_lp().engine) as s:
                    user = s.scalar(sa.select(User).where(User.email == email))
                login_user(user, remember=False)
                return redirect(_role_home())
        return render_template("signup.html", error=err, form=form), (400 if err else 200)

    @ui.post("/logout")
    @login_required
    def logout():
        logout_user()
        return redirect(url_for("ui.login"))

    @ui.get("/")
    def index():
        if current_user.is_authenticated:
            return redirect(_role_home())
        return render_template("landing.html", sent=request.args.get("sent"), errors={}, form={})

    # ── dashboard ─────────────────────────────────────────────────────────────

    @ui.get("/dashboard")
    @login_required
    def dashboard():
        now = utcnow()
        local = now.astimezone(PKT)
        day0 = datetime(local.year, local.month, local.day, tzinfo=PKT).astimezone(UTC)
        month0 = datetime(local.year, local.month, 1, tzinfo=PKT).astimezone(UTC)
        week0 = now - timedelta(days=7)
        engine = _lp().engine

        # base filter: all users (admin and installer) see all leads
        def _base_cond():
            return []

        with read_session(engine) as s:
            bc = _base_cond()
            c = lambda *w: s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*bc, *w)) or 0  # noqa: E731
            mins = [(a - b).total_seconds() / 60 for b, a in s.execute(
                sa.select(Lead.created_at, Lead.contacted_at).where(*bc, Lead.contacted_at >= week0))]
            mins.sort()
            kpi = {
                "new_today": c(Lead.created_at >= day0),
                "hot_open": c(Lead.label == "hot", Lead.status.in_(("new", "contacted", "quoted"))),
                "median_contact": round(mins[len(mins) // 2]) if mins else None,
                "escalated_today": c(Lead.escalated_at >= day0),
                "won_month": c(Lead.status == "won", Lead.closed_at >= month0),
                "lost_month": c(Lead.status == "lost", Lead.closed_at >= month0),
                "pending": c(Lead.analysis_state == "pending"),
            }
            recent = s.scalars(sa.select(Lead).options(joinedload(Lead.owner)).where(*bc).order_by(Lead.created_at.desc()).limit(8)).all()
            # chat history for current user (latest 20, displayed oldest-first)
            chat = list(reversed(s.scalars(
                sa.select(ChatMessage).where(ChatMessage.user_id == current_user.id)
                .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(20)
            ).all()))
        return render_template("dashboard.html", kpi=kpi, recent=recent, chat=chat)

    # ── leads ─────────────────────────────────────────────────────────────────

    @ui.route("/leads", methods=["GET", "POST"])
    @login_required
    def leads():
        engine = _lp().engine

        # POST = submit a new lead from the logged-in user
        if request.method == "POST":
            form = {k: request.form.get(k, "") for k in ("name", "phone", "email", "city", "property_type", "bill_band", "message", "website")}
            data = {**form, "consent": request.form.get("consent") == "on"}
            body, code = _intake(data, "form", owner_id=current_user.id)
            if code >= 400:
                return render_template("leads.html", **_leads_ctx(engine), submit_errors=body.get("errors", {}), submit_form=form), code
            return redirect(url_for("ui.leads", submitted=1))

        return render_template("leads.html", **_leads_ctx(engine), submit_errors={}, submit_form={})

    def _leads_ctx(engine):
        a = request.args
        conds = []
        if a.get("status"):
            conds.append(Lead.status == a["status"])
        if a.get("label"):
            conds.append(Lead.label == a["label"])
        if a.get("source"):
            conds.append(Lead.source == a["source"])
        if a.get("review") == "1":
            conds.append(Lead.needs_review.is_(True))
        if a.get("score_min", type=int) is not None:
            conds.append(Lead.score >= a.get("score_min", type=int))
        if a.get("score_max", type=int) is not None:
            conds.append(Lead.score <= a.get("score_max", type=int))
        for key, json_path in (("intent", "$.intent"), ("urgency", "$.urgency"),
                               ("property", "$.property_type")):
            if a.get(key):
                sub = sa.select(LeadAnalysis.lead_id).where(
                    sa.func.json_extract(LeadAnalysis.extraction, json_path) == a[key])
                conds.append(Lead.id.in_(sub))
        q = a.get("q", "").strip()
        if q:
            like = [Lead.name.contains(q, autoescape=True), Lead.city.contains(q, autoescape=True),
                    Lead.message.contains(q, autoescape=True)]
            digits = "".join(ch for ch in q if ch.isdigit())
            if digits:
                like.append(Lead.phone_e164.contains(digits, autoescape=True))
            try:
                from ..phone import normalize_phone
                like.append(Lead.phone_e164 == normalize_phone(q))
            except (InvalidPhone, ValueError):
                pass
            summary_ids = sa.select(LeadAnalysis.lead_id).where(
                LeadAnalysis.summary.contains(q, autoescape=True))
            like.append(Lead.id.in_(summary_ids))

            from ..search import is_search_enabled, search_similar_leads
            if is_search_enabled(engine):
                query_uid = current_user.id if a.get("owner") == "me" else None
                sim = search_similar_leads(engine, q, query_uid, limit=20)
                if sim:
                    sim_ids = [item["id"] for item in sim]
                    like.append(Lead.id.in_(sim_ids))

            conds.append(sa.or_(*like))
        for key, op in (("from", ">="), ("to", "<")):
            if a.get(key):
                try:
                    d = datetime.fromisoformat(a[key]).replace(tzinfo=PKT).astimezone(UTC)
                    conds.append(Lead.created_at >= d if op == ">=" else Lead.created_at < d + timedelta(days=1))
                except ValueError:
                    pass

        base_conds = list(conds)

        owner = a.get("owner", "")
        if owner == "unassigned":
            conds.append(Lead.owner_id.is_(None))
        elif owner == "me":
            conds.append(Lead.owner_id == current_user.id)
        elif owner.isdigit():
            conds.append(Lead.owner_id == int(owner))

        sort = a.get("sort", "newest")
        order = {
            "newest": Lead.created_at.desc(),
            "oldest": Lead.created_at.asc(),
            "score_desc": Lead.score.desc().nullslast(),
            "score_asc": Lead.score.asc().nullslast(),
            "sla": Lead.created_at.asc(),
        }.get(sort, Lead.created_at.desc())
        per_page = a.get("per_page", type=int)
        per_page = per_page if per_page in (25, 50, 100) else PER_PAGE
        page = max(1, a.get("page", 1, type=int))
        with read_session(engine) as s:
            total = s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*conds)) or 0
            count_all = s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*base_conds)) or 0
            count_me = s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*base_conds, Lead.owner_id == current_user.id)) or 0
            count_unassigned = s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*base_conds, Lead.owner_id.is_(None))) or 0
            rows = s.scalars(sa.select(Lead).options(joinedload(Lead.owner)).where(*conds).order_by(order)
                             .limit(per_page).offset((page - 1) * per_page)).all()
        qargs = {k: v for k, v in a.items() if k != "page"}
        qargs_no_owner = {k: v for k, v in qargs.items() if k != "owner"}
        return dict(rows=rows, total=total, page=page, pages=max(1, -(-total // per_page)),
                    per_page=per_page, args=a, sort=sort,
                    qargs=qargs, qargs_no_owner=qargs_no_owner,
                    counts={"all": count_all, "me": count_me, "unassigned": count_unassigned})

    def _load_detail(s, pid):
        lead = s.scalar(sa.select(Lead).options(joinedload(Lead.owner)).where(Lead.public_id == pid))
        if lead is None:
            abort(404)
        return lead

    @ui.get("/leads/<pid>/row")
    @login_required
    def lead_row(pid):
        with read_session(_lp().engine) as s:
            lead = _load_detail(s, pid)
        _check_lead_access(lead)
        return render_template("_row.html", r=lead)

    def _render_detail(pid, error=None, code=200):
        with read_session(_lp().engine) as s:
            lead = _load_detail(s, pid)
            _check_lead_access(lead)
            an = s.scalar(sa.select(LeadAnalysis).where(LeadAnalysis.lead_id == lead.id))
            sc = s.scalar(sa.select(LeadScore).where(LeadScore.lead_id == lead.id))
            acts = s.scalars(sa.select(Activity).where(Activity.lead_id == lead.id).order_by(Activity.created_at.desc(), Activity.id.desc())).all()
        return render_template("lead.html", lead=lead, an=an, sc=sc, acts=acts, error=error,
                               nxt=allowed_next(lead.status, current_user.role == "admin")), code

    @ui.get("/leads/<pid>")
    @login_required
    def lead_detail(pid):
        return _render_detail(pid)

    @ui.post("/leads/<pid>/status")
    @login_required
    def lead_status(pid):
        to = request.form.get("to", "")
        try:
            with write_session(_lp().engine) as s:
                lead = _load_detail(s, pid)
                _check_lead_access(lead)
                transition(s, lead, to, is_admin=current_user.role == "admin")
        except InvalidTransition as e:
            return _render_detail(pid, str(e), 409)
        except NotPermitted as e:
            return _render_detail(pid, str(e), 403)
        except IntegrityError:
            return _render_detail(pid, "Another open lead already uses this phone number.", 409)
        return redirect(url_for("ui.lead_detail", pid=pid))

    @ui.post("/leads/<pid>/note")
    @login_required
    def lead_note(pid):
        with read_session(_lp().engine) as s:
            lead = _load_detail(s, pid)
        _check_lead_access(lead)
        text = request.form.get("text", "").strip()[:1000]
        if text:
            with write_session(_lp().engine) as s:
                lead = _load_detail(s, pid)
                _check_lead_access(lead)
                s.add(Activity(lead_id=lead.id, type="note", actor="user", payload={"text": text, "by": current_user.email}))
        return redirect(url_for("ui.lead_detail", pid=pid))

    @ui.post("/leads/<pid>/delete")
    @login_required
    def lead_delete(pid):
        with read_session(_lp().engine) as s:
            lead = _load_detail(s, pid)
        _check_lead_access(lead)
        if current_user.role != "admin":
            abort(403)  # only admin can delete
        from ..search import remove_lead_index
        with write_session(_lp().engine) as s:
            lid = lead.id
            s.delete(lead)
        remove_lead_index(_lp().engine, lid)
        return redirect(url_for("ui.leads"))

    # ── chat ─────────────────────────────────────────────────────────────────

    def _chat_history(engine, limit: int = 12) -> list[dict]:
        with read_session(engine) as s:
            rows = s.scalars(
                sa.select(ChatMessage).where(ChatMessage.user_id == current_user.id)
                .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(limit)
            ).all()
        return [{"role": row.role, "content": row.content} for row in reversed(rows)]

    @ui.route("/chat", methods=["GET", "POST"])
    @login_required
    def chat():
        engine = _lp().engine
        settings = _lp().settings
        model_available = True
        answer = None
        question = ""

        if request.method == "POST":
            question = request.form.get("question", "").strip()[:2000]
            if question:
                try:
                    result = answer_with_context(
                        settings, engine, current_user, question, _chat_history(engine, 12)
                    )
                    answer, model_available = result.text, result.model_available
                except Exception:
                    current_app.logger.exception("Chat question failed")
                    answer = "The assistant could not process that question. Please try again."
                    model_available = False
                with write_session(engine) as s:
                    s.add(ChatMessage(user_id=current_user.id, role="user", content=question))
                    s.add(ChatMessage(user_id=current_user.id, role="assistant", content=answer))

        with read_session(engine) as s:
            history = list(reversed(s.scalars(
                sa.select(ChatMessage).where(ChatMessage.user_id == current_user.id)
                .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(50)
            ).all()))

        return render_template("chat.html", history=history, model_available=model_available,
                               last_question=question, last_answer=answer)

    @ui.post("/api/chat")
    @login_required
    @limiter.limit("10 per minute;60 per hour")
    def chat_api():
        """Asynchronous chat endpoint used by app.js; never redirects on success."""
        engine = _lp().engine
        settings = _lp().settings
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = request.form
        raw_question = payload.get("question")
        if raw_question is not None and not isinstance(raw_question, str):
            return jsonify(
                ok=False,
                error="The question must be text.",
                error_code="invalid_question",
            ), 400
        question = (raw_question or "").strip()
        if not question:
            return jsonify(ok=False, error="Please type a question.", error_code="empty_question"), 400
        if len(question) > 2000:
            return jsonify(
                ok=False,
                error="Questions are limited to 2000 characters.",
                error_code="question_too_long",
            ), 400
        try:
            result = answer_with_context(
                settings, engine, current_user, question, _chat_history(engine, 12)
            )
            answer = (result.text or "The assistant returned an empty answer.")[:8000]
            with write_session(engine) as s:
                s.add(ChatMessage(user_id=current_user.id, role="user", content=question))
                s.add(ChatMessage(user_id=current_user.id, role="assistant", content=answer))
        except Exception:
            current_app.logger.exception("Chat API failed")
            return jsonify(
                ok=False,
                error="The assistant could not process that question. Please try again.",
                error_code="server_error",
            ), 500
        live_tools = {
            "get_lead_details", "get_lead_activity", "get_lead_statistics",
            "search_leads", "get_recent_activity", "get_workflow_status",
        }
        source = "local_model"
        has_live = any(item in live_tools for item in result.tools)
        has_source = "search_project_knowledge" in result.tools
        if has_live and has_source:
            source = "mixed"
        elif has_live:
            source = "live_database"
        elif has_source:
            source = "verified_repository"
        return jsonify(
            ok=result.error_code is None,
            answer=answer,
            sources=result.sources[:8],
            error_code=result.error_code,
            meta={
                "intent": result.intent,
                "used_model": result.used_model,
                "tools": result.tools,
                "source": source,
            },
        )

    # ── automation + settings ─────────────────────────────────────────────────

    @ui.get("/automation")
    @login_required
    def automation():
        if current_user.role != "admin":
            abort(403)
        st = request.args.get("status", "")
        with read_session(_lp().engine) as s:
            q = sa.select(WebhookEvent).order_by(WebhookEvent.id.desc()).limit(100)
            if st:
                q = q.where(WebhookEvent.status == st)
            rows = s.scalars(q).all()
        return render_template("automation.html", rows=rows, st=st)

    @ui.post("/automation/<int:eid>/retry")
    @admin_required
    def automation_retry(eid):
        with write_session(_lp().engine) as s:
            ev = s.get(WebhookEvent, eid)
            if ev is None or ev.direction != "out" or ev.status != "failed":
                abort(404)
            ev.status, ev.attempts, ev.next_attempt_at, ev.locked_until, ev.error = "pending", 0, 0.0, None, None
        return redirect(url_for("ui.automation"))

    @ui.route("/settings", methods=["GET", "POST"])
    @admin_required
    def settings_page():
        lp = _lp()
        msg = err = None
        if request.method == "POST":
            try:
                hot, warm, sla = (int(request.form[k]) for k in ("hot_threshold", "warm_threshold", "sla_minutes"))
                if not (0 < warm < hot <= 100) or sla < 1:
                    raise ValueError
            except (ValueError, KeyError):
                err = "Thresholds must satisfy 0 < warm < hot <= 100, and the SLA must be at least 1 minute."
            else:
                vals = {"hot_threshold": hot, "warm_threshold": warm, "sla_minutes": sla,
                        "owner_email": request.form.get("owner_email", "").strip()[:200],
                        "backup_email": request.form.get("backup_email", "").strip()[:200]}
                with write_session(lp.engine) as s:
                    for k, v in vals.items():
                        s.merge(AppSetting(key=k, value={"v": v}))
                msg = "Settings saved."
        return render_template("settings.html", cfg=app_settings(lp.engine, lp.settings), msg=msg, error=err), (400 if err else 200)

    # ── admin ─────────────────────────────────────────────────────────────────

    @ui.get("/admin")
    @admin_required
    def admin_overview():
        engine = _lp().engine
        with read_session(engine) as s:
            c = lambda *w: s.scalar(sa.select(sa.func.count()).select_from(Lead).where(*w)) or 0  # noqa: E731
            uc = lambda *w: s.scalar(sa.select(sa.func.count()).select_from(User).where(*w)) or 0  # noqa: E731
            jc = lambda *w: s.scalar(sa.select(sa.func.count()).select_from(Job).where(*w)) or 0  # noqa: E731
            stats = {
                "total_leads": c(),
                "hot_leads": c(Lead.label == "hot"),
                "pending_leads": c(Lead.analysis_state == "pending"),
                "total_users": uc(),
                "active_users": uc(User.active.is_(True)),
                "failed_jobs": jc(Job.state == "failed"),
                "queued_jobs": jc(Job.state == "queued"),
            }
            recent_leads = s.scalars(sa.select(Lead).options(joinedload(Lead.owner)).order_by(Lead.created_at.desc()).limit(10)).all()
            failed_jobs = s.scalars(
                sa.select(Job).where(Job.state == "failed").order_by(Job.id.desc()).limit(20)
            ).all()
            users = s.scalars(sa.select(User).order_by(User.id)).all()
        return render_template("admin.html", stats=stats, recent_leads=recent_leads,
                               failed_jobs=failed_jobs, users=users)

    @ui.route("/admin/users", methods=["GET", "POST"])
    @admin_required
    def admin_users():
        engine = _lp().engine
        msg = err = None
        if request.method == "POST":
            action = request.form.get("action", "")
            target_id = request.form.get("user_id", type=int)

            if action == "create":
                name = request.form.get("name", "").strip()
                email = request.form.get("email", "").strip().lower()
                pw = request.form.get("password", "")
                role = request.form.get("role", "user")
                if role not in ("admin", "user"):
                    role = "user"
                if len(pw) < MIN_PASSWORD_LEN:
                    err = f"Password must be at least {MIN_PASSWORD_LEN} characters."
                elif not email or "@" not in email:
                    err = "A valid email is required."
                else:
                    try:
                        with write_session(engine) as s:
                            s.add(User(email=email, name=name,
                                       password_hash=generate_password_hash(pw),
                                       role=role, active=True))
                        msg = f"User '{email}' created with role='{role}'."
                    except IntegrityError:
                        err = f"Email '{email}' is already in use."

            elif action in ("disable", "enable") and target_id:
                _guard_admin_self(target_id, engine, action)
                new_active = (action == "enable")
                with write_session(engine) as s:
                    u = s.get(User, target_id)
                    if u:
                        u.active = new_active
                msg = f"User {'enabled' if new_active else 'disabled'}."

            elif action == "change_role" and target_id:
                new_role = request.form.get("new_role", "user")
                if new_role not in ("admin", "user"):
                    err = "Invalid role."
                else:
                    _guard_admin_self(target_id, engine, "change_role", new_role=new_role)
                    with write_session(engine) as s:
                        u = s.get(User, target_id)
                        if u:
                            u.role = new_role
                    msg = "Role updated."

        with read_session(engine) as s:
            users = s.scalars(sa.select(User).order_by(User.id)).all()
        return render_template("admin_users.html", users=users, msg=msg, error=err)

    def _guard_admin_self(target_id: int, engine, action: str, new_role: str | None = None) -> None:
        """Prevent an admin from disabling/demoting themselves or the last admin."""
        if target_id == current_user.id:
            abort(400, "You cannot disable or change your own account.")
        with read_session(engine) as s:
            target = s.get(User, target_id)
            if target is None:
                abort(404)
            # Block demoting/disabling the last remaining admin
            if target.role == "admin":
                admin_count = s.scalar(
                    sa.select(sa.func.count()).select_from(User)
                    .where(User.role == "admin", User.active.is_(True))
                ) or 0
                if admin_count <= 1:
                    abort(400, "Cannot disable or demote the last active admin.")
            # If changing role from admin to user, same check
            if action == "change_role" and new_role == "user" and target.role == "admin":
                admin_count = s.scalar(
                    sa.select(sa.func.count()).select_from(User)
                    .where(User.role == "admin", User.active.is_(True))
                ) or 0
                if admin_count <= 1:
                    abort(400, "Cannot demote the last active admin.")

    @ui.get("/admin/users/<int:uid>/leads")
    @admin_required
    def admin_user_leads(uid):
        engine = _lp().engine
        with read_session(engine) as s:
            user = s.get(User, uid)
            if user is None:
                abort(404)
            rows = s.scalars(
                sa.select(Lead).options(joinedload(Lead.owner)).where(Lead.owner_id == uid).order_by(Lead.created_at.desc()).limit(100)
            ).all()
        return render_template("admin_user_leads.html", target_user=user, rows=rows)

    @ui.post("/admin/leads/<pid>/reassign")
    @admin_required
    def admin_lead_reassign(pid):
        new_owner_id = request.form.get("owner_id", type=int)
        engine = _lp().engine
        with write_session(engine) as s:
            lead = s.scalar(sa.select(Lead).where(Lead.public_id == pid))
            if lead is None:
                abort(404)
            lead.owner_id = new_owner_id  # None = admin-owned
        return redirect(url_for("ui.lead_detail", pid=pid))

    app.register_blueprint(ui)
