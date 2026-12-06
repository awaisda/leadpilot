"""CSP regression: every rendered page must contain no inline style/script.

The old suite only checked the landing page, which is why 26 inline `style=`
attributes in authenticated templates were silently broken by `style-src 'self'`.
"""
from __future__ import annotations

import re

import sqlalchemy as sa

from leadpilot.db import Lead, read_session

from .conftest import make_lead

INLINE_STYLE = re.compile(r"\bstyle\s*=", re.IGNORECASE)
INLINE_SCRIPT = re.compile(r"<script\b[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)
EVENT_HANDLER = re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)

PAGES = (
    "/dashboard",
    "/leads",
    "/chat",
    "/admin",
    "/admin/users",
    "/settings",
    "/automation",
    "/apply",
    "/pipeline",
    "/account",
    "/notifications",
)


def _clean(html: str) -> None:
    assert INLINE_STYLE.search(html) is None
    assert EVENT_HANDLER.search(html) is None
    for body in INLINE_SCRIPT.findall(html):
        assert body.strip() == "", f"inline script body: {body[:80]}"


def test_authenticated_pages_have_no_inline_code(admin_client):
    for path in PAGES:
        r = admin_client.get(path)
        assert r.status_code == 200, path
        _clean(r.get_data(as_text=True))


def test_lead_detail_has_no_inline_code(admin_client, engine):
    lead_id = make_lead(engine, name="CSP Lead")
    with read_session(engine) as s:
        public_id = s.scalar(sa.select(Lead.public_id).where(Lead.id == lead_id))
    r = admin_client.get(f"/leads/{public_id}")
    assert r.status_code == 200
    _clean(r.get_data(as_text=True))


def test_public_pages_have_no_inline_code(client):
    for path in ("/", "/apply", "/login", "/track"):
        r = client.get(path)
        assert r.status_code == 200, path
        _clean(r.get_data(as_text=True))
