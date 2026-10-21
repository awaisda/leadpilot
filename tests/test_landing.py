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
# Test 1: Anonymous GET / returns 200, form, and auth links
# ---------------------------------------------------------------------------

def test_anonymous_get_landing_page(client):
    r = client.get("/")
    assert r.status_code == 200
    content = r.data.decode("utf-8")
    assert 'name="phone"' in content
    assert 'href="/login"' in content
    assert 'href="/signup"' in content
    assert "LeadPilot" in content
    assert "Solar enquiries answered, scored and followed up" in content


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
    assert r_user.headers["Location"].endswith("/leads")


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
# Test 4: Landing form success: creates lead, redirects to /?sent=1#apply
# ---------------------------------------------------------------------------

def test_landing_form_success(client, engine):
    data = {
        "origin": "home",
        "name": "Fatima Noor",
        "phone": "03001234567",
        "email": "fatima@test.com",
        "city": "Lahore",
        "property_type": "home",
        "bill_band": "20_40k",
        "message": "Need 10kW hybrid solar system for 1 kanal house",
        "consent": "on",
        "website": "",  # honeypot
    }
    r = client.post("/apply", data=data)
    assert r.status_code == 302
    assert r.headers["Location"] == "/?sent=1#apply"

    # Follow redirect
    r_follow = client.get("/?sent=1#apply")
    assert r_follow.status_code == 200
    assert b"Thanks! We have received your enquiry and will call you soon." in r_follow.data
    assert b'role="status"' in r_follow.data

    with read_session(engine) as s:
        lead = s.scalar(sa.select(Lead).where(Lead.name == "Fatima Noor"))
        assert lead is not None
        assert lead.phone_e164 == "+923001234567"


# ---------------------------------------------------------------------------
# Test 5: Landing form errors preserve and escape inputs with correct status
# ---------------------------------------------------------------------------

def test_landing_form_errors_and_escaping(client):
    xss_payload = '<script>alert("xss")</script>'
    data = {
        "origin": "home",
        "name": xss_payload,
        "phone": "invalid_phone",
        "city": "Rawalpindi",
        "message": "Please contact soon",
        # consent omitted
        "website": "",
    }
    r = client.post("/apply", data=data)
    assert r.status_code == 400
    html_text = r.data.decode("utf-8")

    # Renders landing page
    assert "Solar enquiries answered, scored and followed up" in html_text
    assert 'role="alert"' in html_text
    assert "Please fix the errors below" in html_text or "Please correct the following errors" in html_text

    # Preserved values are HTML-escaped; raw unescaped script tag is absent
    assert "&lt;script&gt;" in html_text
    assert "<script>alert" not in html_text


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
        "origin": "home",
        "name": "Bot User",
        "phone": "03009999991",
        "consent": "on",
        "message": "Spam",
        "website": "http://spambot.example.com",
    })
    assert r_hp.status_code == 302
    assert r_hp.headers["Location"] == "/?sent=1#apply"

    # 2. First valid post
    r1 = c.post("/apply", data={
        "origin": "home",
        "name": "First Lead",
        "phone": "03009999992",
        "consent": "on",
        "message": "First message",
    })
    assert r1.status_code == 302

    # Duplicate phone returns 200 from _intake and redirects to /?sent=1#apply like /apply
    r_dup = c.post("/apply", data={
        "origin": "home",
        "name": "Duplicate Lead",
        "phone": "03009999992",
        "consent": "on",
        "message": "Duplicate message",
    })
    assert r_dup.status_code == 302
    assert r_dup.headers["Location"] == "/?sent=1#apply"

    # 3. Rate limiting (5 per minute limit on /apply POST):
    # Posts 4 and 5
    c.post("/apply", data={"origin": "home", "phone": "03009999993", "name": "A", "consent": "on", "message": "M"})
    c.post("/apply", data={"origin": "home", "phone": "03009999994", "name": "B", "consent": "on", "message": "M"})

    # 6th POST in minute returns 429 on landing page
    r6 = c.post("/apply", data={"origin": "home", "phone": "03009999995", "name": "C", "consent": "on", "message": "M"})
    assert r6.status_code == 429
    assert b"Solar enquiries answered, scored and followed up" in r6.data or b"Too Many Requests" in r6.data or b"Too many submissions" in r6.data


# ---------------------------------------------------------------------------
# Test 7: POST without origin and with unknown origin behaves like /apply
# ---------------------------------------------------------------------------

def test_post_without_or_unknown_origin_behaves_like_apply(client):
    # Without origin -> validation error renders apply.html
    r_no_origin = client.post("/apply", data={"name": "No Origin", "phone": "invalid"})
    assert r_no_origin.status_code == 400
    assert b"<title>Get a solar quote</title>" in r_no_origin.data

    # Unknown origin -> validation error renders apply.html
    r_unk_origin = client.post("/apply", data={"origin": "unknown_origin", "name": "Unk Origin", "phone": "invalid"})
    assert r_unk_origin.status_code == 400
    assert b"<title>Get a solar quote</title>" in r_unk_origin.data

    # Success without origin redirects to /apply?sent=1
    r_succ = client.post("/apply", data={
        "name": "Standard Apply",
        "phone": "03007777777",
        "consent": "on",
        "message": "Quote",
    })
    assert r_succ.status_code == 302
    assert r_succ.headers["Location"] == "/apply?sent=1"


# ---------------------------------------------------------------------------
# Test 8: Standalone GET /apply renders same fields; /login, /signup, /healthz 200
# ---------------------------------------------------------------------------

def test_standalone_apply_and_core_endpoints(client):
    r_apply = client.get("/apply")
    assert r_apply.status_code == 200
    assert b"<title>Get a solar quote</title>" in r_apply.data
    assert b'name="name"' in r_apply.data
    assert b'name="phone"' in r_apply.data
    assert b'name="email"' in r_apply.data
    assert b'name="city"' in r_apply.data
    assert b'name="property_type"' in r_apply.data
    assert b'name="bill_band"' in r_apply.data
    assert b'name="message"' in r_apply.data
    assert b'name="consent"' in r_apply.data
    assert b'name="website"' in r_apply.data

    # Core endpoints still 200
    r_login = client.get("/login")
    assert r_login.status_code == 200
    assert b"Back to home" in r_login.data

    r_signup = client.get("/signup")
    assert r_signup.status_code == 200
    assert b"Back to home" in r_signup.data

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

