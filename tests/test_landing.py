"""Tests for the public landing page with lead form, login, and sign up."""
from __future__ import annotations

import re
import urllib.parse

import sqlalchemy as sa
from flask import render_template_string

from leadpilot.app import create_app
from leadpilot.config import Settings
from leadpilot.db import Lead, create_all, make_engine, migrate_schema, read_session

# ---------------------------------------------------------------------------
# Test 1: Anonymous GET / links to the order form, tracking and staff sign in
# ---------------------------------------------------------------------------

def test_anonymous_get_landing_page(client):
    r = client.get("/")
    assert r.status_code == 200
    content = r.data.decode("utf-8")
    for expected in ('href="/apply"', 'href="/track"', 'href="/login"', "LeadPilot"):
        assert expected in content
    assert "/signup" not in content


# ---------------------------------------------------------------------------
# Test 2: Authenticated user and admin GET / still redirect as before
# ---------------------------------------------------------------------------

def test_authenticated_user_and_admin_redirect(admin_client, user_client):
    r_admin = admin_client.get("/")
    assert r_admin.status_code == 302
    assert r_admin.headers["Location"].endswith("/dashboard") or r_admin.headers["Location"].endswith("/admin")

    uc, _ = user_client
    r_user = uc.get("/")
    assert r_user.status_code == 302
    assert r_user.headers["Location"].endswith("/dashboard")


# ---------------------------------------------------------------------------
# Test 3: No inline script body, no style= attr, no on*= handler, no external URLs
# ---------------------------------------------------------------------------

def test_landing_csp_and_no_inline_code(client):
    r = client.get("/")
    assert r.status_code == 200
    html_text = r.data.decode("utf-8")

    # CSP header check
    csp = r.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "style-src 'self'" in csp

    # No style= attributes anywhere
    assert re.search(r'\bstyle\s*=', html_text, re.IGNORECASE) is None

    # No on*= event handlers (e.g. onclick=, onload=)
    assert re.search(r'\bon[a-z]+\s*=', html_text, re.IGNORECASE) is None

    # No inline <script> tag with body
    script_matches = re.findall(r'<script\b[^>]*>(.*?)</script>', html_text, re.DOTALL | re.IGNORECASE)
    for body in script_matches:
        assert body.strip() == "", f"Inline script body detected: {body}"

    # No external http:// or https:// URLs pointing outside the app
    urls = re.findall(r'https?://[^\s"\'<>]+', html_text)
    allowed_hosts = {"localhost", "127.0.0.1", "lp.test", "localhost:8000", "127.0.0.1:8000"}
    for u in urls:
        parsed = urllib.parse.urlparse(u)
        assert parsed.netloc in allowed_hosts, f"External URL found: {u}"


# ---------------------------------------------------------------------------
# Test 4: Order form success shows a tracking code once
# ---------------------------------------------------------------------------

def test_order_form_success(client, engine):
    r = client.post("/apply", data={
        "name": "Fatima Noor", "phone": "03001234567", "city": "Lahore", "property_type": "home",
        "bill_band": "20_40k", "message": "Need 10kW hybrid solar system", "consent": "on", "website": "",
    })
    assert r.status_code == 302 and r.headers["Location"] == "/apply?sent=1"
    with read_session(engine) as s:
        lead = s.scalar(sa.select(Lead).where(Lead.name == "Fatima Noor"))
    assert lead.phone_e164 == "+923001234567"
    page = client.get("/apply?sent=1").get_data(as_text=True)
    assert lead.tracking_code in page and 'role="status"' in page


# ---------------------------------------------------------------------------
# Test 5: Form errors preserve and escape inputs
# ---------------------------------------------------------------------------

def test_form_errors_and_escaping(client):
    r = client.post("/apply", data={"name": '<script>alert("xss")</script>', "phone": "invalid",
                                    "message": "Please contact soon"})
    assert r.status_code == 400
    html_text = r.data.decode("utf-8")
    assert 'role="alert"' in html_text and "Please fix the errors below" in html_text
    assert "&lt;script&gt;" in html_text and "<script>alert" not in html_text


# ---------------------------------------------------------------------------
# Test 6: Honeypot, duplicate phone, and 6th POST in minute returns 429
# ---------------------------------------------------------------------------

def test_honeypot_duplicate_and_rate_limit(tmp_path, scorer_file):
    s = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path}/t_rl.db",
        ratelimit_enabled=True,
        scorer_path=scorer_file,
    )
    e = make_engine(s.database_url)
    create_all(e)
    migrate_schema(e)
    test_app = create_app(s, csrf_enabled=False, engine=e)
    c = test_app.test_client()

    # 1. Honeypot filled: silently succeeds like /apply
    r_hp = c.post("/apply", data={
        "name": "Bot User",
        "phone": "03009999991",
        "consent": "on",
        "message": "Spam",
        "website": "http://spambot.example.com",
    })
    assert r_hp.status_code == 302
    assert r_hp.headers["Location"] == "/apply?sent=1"

    # 2. First valid post
    r1 = c.post("/apply", data={
        "name": "First Lead",
        "phone": "03009999992",
        "consent": "on",
        "message": "First message",
    })
    assert r1.status_code == 302

    # Duplicate phone returns 200 from _intake and redirects to /?sent=1#apply like /apply
    r_dup = c.post("/apply", data={
        "name": "Duplicate Lead",
        "phone": "03009999992",
        "consent": "on",
        "message": "Duplicate message",
    })
    assert r_dup.status_code == 302
    assert r_dup.headers["Location"] == "/apply?sent=1"

    # 3. Rate limiting (5 per minute limit on /apply POST):
    # Posts 4 and 5
    c.post("/apply", data={"phone": "03009999993", "name": "A", "consent": "on", "message": "M"})
    c.post("/apply", data={"phone": "03009999994", "name": "B", "consent": "on", "message": "M"})

    # 6th POST in a minute is rate limited
    r6 = c.post("/apply", data={"phone": "03009999995", "name": "C", "consent": "on", "message": "M"})
    assert r6.status_code == 429


# ---------------------------------------------------------------------------
# Test 8: Core public endpoints
# ---------------------------------------------------------------------------

def test_standalone_apply_and_core_endpoints(client):
    r_apply = client.get("/apply")
    assert r_apply.status_code == 200
    assert b"<title>Get a solar quote</title>" in r_apply.data
    for field in ("name", "phone", "email", "city", "property_type", "bill_band", "message", "consent", "website"):
        assert f'name="{field}"'.encode() in r_apply.data
    assert b"Back to home" in client.get("/login").data
    assert client.get("/track").status_code == 200
    assert client.get("/healthz").status_code == 200


# ---------------------------------------------------------------------------
# Test 9: Base template renders children in the new app shell
# ---------------------------------------------------------------------------

def test_base_template_renders_child_body(app):
    """The app shell intentionally changed; child content must still render.

    The previous version asserted byte-identical output to the old top-nav
    template, which made any design-system change impossible. See
    docs/overhaul/DECISIONS.md (D-011).
    """
    with app.test_request_context():
        child = ('{% extends "base.html" %}{% block title %}Quote{% endblock %}'
                 '{% block body %}<h1>Quote Body</h1>{% endblock %}')
        rendered = render_template_string(child)
        assert "<h1>Quote Body</h1>" in rendered
        assert 'name="color-scheme"' in rendered
        assert "theme-init.js" in rendered

