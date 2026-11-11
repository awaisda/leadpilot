"""Flask application factory."""
from __future__ import annotations

import logging
from types import SimpleNamespace

import sqlalchemy as sa
from flask import Flask, jsonify, redirect, request, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_talisman import Talisman
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import Settings
from .db import User, create_all, make_engine, migrate_schema, read_session

csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = "ui.login"
login_manager.login_message = "Please sign in to access this page."
login_manager.login_message_category = "info"

CSP = {
    "default-src": "'self'", "script-src": "'self'", "style-src": "'self'", "img-src": ["'self'", "data:"],
    "font-src": "'self'", "connect-src": "'self'", "frame-ancestors": "'none'", "base-uri": "'none'",
    "form-action": "'self'",
}


def create_app(settings: Settings | None = None, *, csrf_enabled: bool = True, engine=None) -> Flask:
    settings = settings or Settings.from_env()
    app = Flask(__name__, template_folder="web/templates", static_folder="web/static")
    app.config.update(
        SECRET_KEY=settings.secret_key, MAX_CONTENT_LENGTH=16 * 1024, SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=settings.is_prod,
        PERMANENT_SESSION_LIFETIME=8 * 3600,
        WTF_CSRF_ENABLED=csrf_enabled, WTF_CSRF_TIME_LIMIT=8 * 3600,
        RATELIMIT_ENABLED=settings.ratelimit_enabled,
        RATELIMIT_HEADERS_ENABLED=False,
    )
    if settings.trust_proxy:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)  # type: ignore[method-assign]

    engine = engine or make_engine(settings.database_url)
    create_all(engine)
    migrate_schema(engine)  # idempotent: adds new columns / migrates roles

    app.extensions["lp"] = SimpleNamespace(settings=settings, engine=engine)

    Talisman(app, content_security_policy=CSP, force_https=settings.is_prod, strict_transport_security=settings.is_prod,
             session_cookie_secure=settings.is_prod, frame_options="DENY")
    csrf.init_app(app)
    login_manager.init_app(app)
    limiter = Limiter(get_remote_address, app=app, storage_uri="memory://", default_limits=[])
    app.extensions["lp"].limiter = limiter

    @login_manager.user_loader
    def _load(uid: str):
        with read_session(engine) as s:
            user = s.get(User, int(uid))
        # Block disabled users: treat as not logged in
        if user is not None and not user.active:
            return None
        return user

    @login_manager.unauthorized_handler
    def _unauthorized():
        if request.path.startswith("/api/"):
            return jsonify(error="Authentication required.", code="auth_required"), 401
        return redirect(url_for("ui.login", next=request.path))

    @app.errorhandler(CSRFError)
    def _csrf_error(error):
        # Browser fetch() calls need a JSON error instead of the default HTML page.
        if request.path.startswith("/api/"):
            return jsonify(error="CSRF token missing or invalid.", code="csrf_failed"), 400
        return error.description, 400

    from .internal.routes import bp as internal_bp
    from .web.routes import register

    csrf.exempt(internal_bp)
    app.register_blueprint(internal_bp)
    register(app, limiter, csrf)

    @app.errorhandler(413)
    def _too_big(_e):
        return jsonify(error="request too large"), 413

    @app.errorhandler(403)
    def _forbidden(_e):
        from flask import render_template
        return render_template("403.html"), 403

    @app.get("/healthz")
    def healthz():
        try:
            with engine.connect() as c:
                c.execute(sa.text("SELECT 1"))
            return jsonify(status="ok", chain=list(settings.extractor_chain))
        except Exception:
            return jsonify(status="db_error"), 503

    if not app.debug:
        logging.getLogger("werkzeug").setLevel(logging.WARNING)
    return app
