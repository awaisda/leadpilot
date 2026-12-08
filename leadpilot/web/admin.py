"""Admin overview, team, automation and settings."""
from __future__ import annotations

from datetime import datetime

import httpx
import sqlalchemy as sa
from flask import abort, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from werkzeug.security import generate_password_hash

from ..db import AppSetting, AuditLog, Job, Lead, User, WebhookEvent, read_session, utcnow, write_session
from ..jobs.worker import app_settings
from ..leads.assign import audit
from .common import MIN_PASSWORD_LEN, admin_required, lp


def _worker_alive() -> bool:
    with read_session(lp().engine) as s:
        row = s.get(AppSetting, "worker_heartbeat")
    return bool(row) and (utcnow() - datetime.fromisoformat(row.value["v"])).total_seconds() < 120


def _n8n_alive() -> bool:
    try:
        return httpx.get(f"{lp().settings.n8n_base_url}/healthz", timeout=0.25).status_code == 200
    except httpx.HTTPError:
        return False


def register(app, ui, limiter):
    # ── automation + settings ─────────────────────────────────────────────────

    @ui.get("/automation")
    @admin_required
    def automation():
        st = request.args.get("status", "")
        with read_session(lp().engine) as s:
            q = sa.select(WebhookEvent).order_by(WebhookEvent.id.desc()).limit(100)
            if st:
                q = q.where(WebhookEvent.status == st)
            rows = s.scalars(q).all()
        counts = dict(s.execute(sa.select(WebhookEvent.status, sa.func.count()).group_by(WebhookEvent.status)).all())
        return render_template("automation.html", rows=rows, st=st, counts=counts, worker=_worker_alive(),
                               n8n=_n8n_alive(), n8n_url=lp().settings.n8n_base_url)

    @ui.post("/automation/<int:eid>/retry")
    @admin_required
    def automation_retry(eid):
        with write_session(lp().engine) as s:
            ev = s.get(WebhookEvent, eid)
            if ev is None or ev.direction != "out" or ev.status != "failed":
                abort(404)
            ev.status, ev.attempts, ev.next_attempt_at, ev.locked_until, ev.error = "pending", 0, 0.0, None, None
        return redirect(url_for("ui.automation"))

    @ui.post("/automation/retry-failed")
    @admin_required
    def automation_retry_all():
        with write_session(lp().engine) as s:
            s.execute(sa.update(WebhookEvent).where(WebhookEvent.direction == "out", WebhookEvent.status == "failed")
                      .values(status="pending", attempts=0, next_attempt_at=0.0, locked_until=None, error=None))
        return redirect(url_for("ui.automation"))

    @ui.route("/settings", methods=["GET", "POST"])
    @admin_required
    def settings_page():
        ctx = lp()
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
                with write_session(ctx.engine) as s:
                    for k, v in vals.items():
                        s.merge(AppSetting(key=k, value={"v": v}))
                    audit(s, current_user, "settings")
                msg = "Settings saved."
        return render_template("settings.html", cfg=app_settings(ctx.engine, ctx.settings), msg=msg, error=err), (400 if err else 200)

    # ── admin ─────────────────────────────────────────────────────────────────

    @ui.get("/admin")
    @admin_required
    def admin_overview():
        engine = lp().engine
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
            recent_audit = s.execute(sa.select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id)
                                     .order_by(AuditLog.id.desc()).limit(25)).all()
            team = s.execute(sa.select(User, sa.func.count(Lead.id),
                                       sa.func.coalesce(sa.func.sum(sa.case((Lead.status == "won", 1), else_=0)), 0))
                             .outerjoin(Lead, Lead.owner_id == User.id).where(User.role == "user")
                             .group_by(User.id).order_by(User.id)).all()
            stats["unassigned"] = c(Lead.owner_id.is_(None), Lead.status.in_(("new", "contacted", "quoted")))
            failed_jobs = s.scalars(
                sa.select(Job).where(Job.state == "failed").order_by(Job.id.desc()).limit(20)
            ).all()
        return render_template("admin.html", stats=stats, team=team, recent_audit=recent_audit,
                               failed_jobs=failed_jobs, worker=_worker_alive())

    @ui.route("/admin/users", methods=["GET", "POST"])
    @admin_required
    def admin_users():
        engine = lp().engine
        msg = err = None
        if request.method == "POST":
            action = request.form.get("action", "")
            target_id = request.form.get("user_id", type=int)

            if action == "create":
                name = request.form.get("name", "").strip()
                email = request.form.get("email", "").strip().lower()
                pw = request.form.get("password", "")
                role = request.form.get("role", "user")
                city = request.form.get("city", "").strip()[:60] or None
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
                                       role=role, active=True, city=city))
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

            elif action == "set_city" and target_id:
                with write_session(engine) as s:
                    u = s.get(User, target_id)
                    if u:
                        u.city = request.form.get("city", "").strip()[:60] or None
                msg = "City saved."

            elif action == "reset_password" and target_id:
                pw = request.form.get("password", "")
                if len(pw) < MIN_PASSWORD_LEN:
                    err = f"Password must be at least {MIN_PASSWORD_LEN} characters."
                else:
                    with write_session(engine) as s:
                        u = s.get(User, target_id)
                        if u:
                            u.password_hash = generate_password_hash(pw)
                    msg = "Password reset."

            if msg:
                with write_session(engine) as s:
                    audit(s, current_user, f"user_{action}", str(target_id or request.form.get("email", "")))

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
        engine = lp().engine
        with read_session(engine) as s:
            user = s.get(User, uid)
            if user is None:
                abort(404)
            rows = s.scalars(
                sa.select(Lead).options(joinedload(Lead.owner)).where(Lead.owner_id == uid).order_by(Lead.created_at.desc()).limit(100)
            ).all()
        return render_template("admin_user_leads.html", target_user=user, rows=rows)
