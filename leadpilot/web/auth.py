"""Sign in, sign out, own account. There is no public signup: an admin creates staff accounts."""
from __future__ import annotations

import time
from urllib.parse import urlparse

import sqlalchemy as sa
from flask import redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import Notification, User, read_session, utcnow, write_session
from ..leads.assign import audit
from .common import MIN_PASSWORD_LEN, lp

MAX_FAILURES, LOCK_S = 5, 15 * 60


def _safe_next(nxt: str) -> str:
    """Return nxt only if it is a safe relative URL on this site."""
    if nxt and nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt:
        parsed = urlparse(nxt)
        if not parsed.scheme and not parsed.netloc:
            return nxt
    return ""


def _role_home() -> str:
    return url_for("ui.admin_overview" if current_user.role == "admin" else "ui.dashboard")


def register(app, ui, limiter):
    # shortcut: in-memory lockout, reset on restart; move to a table if there is ever a second web process
    failures: dict[str, tuple[int, float]] = {}

    @ui.route("/login", methods=["GET", "POST"])
    @limiter.limit("10 per minute", methods=["POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(_role_home())
        if request.method == "GET":
            return render_template("login.html", error=None)
        email = request.form.get("email", "").strip().lower()
        count, until = failures.get(email, (0, 0.0))
        if until > time.monotonic():
            return render_template("login.html", error="Too many failed attempts. Try again in 15 minutes."), 429
        with read_session(lp().engine) as s:
            user = s.scalar(sa.select(User).where(User.email == email))
        if user and not user.active:
            return render_template("login.html", error="This account has been disabled. Contact your administrator."), 401
        if user and check_password_hash(user.password_hash, request.form.get("password", "")):
            failures.pop(email, None)
            login_user(user, remember=False)
            with write_session(lp().engine) as s:
                audit(s, user, "login")
            return redirect(_safe_next(request.args.get("next", "")) or _role_home())
        count += 1
        failures[email] = (0, time.monotonic() + LOCK_S) if count >= MAX_FAILURES else (count, 0.0)
        return render_template("login.html", error="Email or password is incorrect."), 401

    @ui.post("/logout")
    @login_required
    def logout():
        logout_user()
        return redirect(url_for("ui.login"))

    @ui.get("/")
    def index():
        if current_user.is_authenticated:
            return redirect(_role_home())
        return render_template("landing.html")

    @ui.route("/account", methods=["GET", "POST"])
    @login_required
    @limiter.limit("10 per minute", methods=["POST"])
    def account():
        msg = err = None
        if request.method == "POST":
            old, new = request.form.get("current", ""), request.form.get("new", "")
            if not check_password_hash(current_user.password_hash, old):
                err = "Current password is incorrect."
            elif len(new) < MIN_PASSWORD_LEN:
                err = f"Password must be at least {MIN_PASSWORD_LEN} characters."
            else:
                with write_session(lp().engine) as s:
                    s.get(User, current_user.id).password_hash = generate_password_hash(new)
                    audit(s, current_user, "password_changed")
                msg = "Password changed."
        return render_template("account.html", msg=msg, error=err), (400 if err else 200)

    @ui.get("/notifications")
    @login_required
    def notifications():
        with write_session(lp().engine) as s:
            rows = s.scalars(sa.select(Notification).where(Notification.user_id == current_user.id)
                             .order_by(Notification.id.desc()).limit(60)).all()
            fresh = {r.id for r in rows if r.read_at is None}
            s.execute(sa.update(Notification).where(Notification.user_id == current_user.id,
                                                    Notification.read_at.is_(None)).values(read_at=utcnow()))
        return render_template("notifications.html", rows=rows, fresh=fresh)
