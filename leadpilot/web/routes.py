"""Registers the web modules on the app."""
from __future__ import annotations

from flask import Blueprint

from . import admin, auth, chat, leads, public
from .common import register_template_helpers


def register(app, limiter, csrf):
    register_template_helpers(app)
    public.register(app, limiter, csrf)
    ui = Blueprint("ui", __name__)
    for module in (auth, leads, chat, admin):
        module.register(app, ui, limiter)
    app.register_blueprint(ui)
