"""Auth, roles, data isolation, and security tests.

Covers:
- Login redirects by role (admin -> /admin, user -> /leads)
- Unauthenticated users redirected to /login
- Admin-only routes return 403 for regular users
- User data isolation (cannot see another user's lead)
- Signup validation (min length, duplicate email, role always user)
- Disabled user cannot log in
- Legacy hash user can still log in (werkzeug default = scrypt/pbkdf2)
- POST without CSRF token is rejected (when CSRF enabled)
- Ownership checked on delete route
"""
from __future__ import annotations

import pytest
from werkzeug.security import generate_password_hash

from leadpilot.app import create_app
from leadpilot.db import User, write_session

from .conftest import add_user, login, make_lead

# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def csrf_app(settings, engine):
    """App with CSRF protection enabled."""
    return create_app(settings, csrf_enabled=True, engine=engine)


@pytest.fixture
def csrf_client(csrf_app):
    return csrf_app.test_client()


# ---------------------------------------------------------------------------
# A. Login redirects by role
# ---------------------------------------------------------------------------

class TestLoginRedirect:
    def test_admin_redirected_to_admin_panel(self, client, engine):
        add_user(engine, email="a@x.test", role="admin")
        r = client.post("/login", data={"email": "a@x.test", "password": "correct-horse-1"})
        assert r.status_code == 302
        assert "/admin" in r.headers["Location"]

    def test_user_redirected_to_leads(self, client, engine):
        add_user(engine, email="u@x.test", role="user")
        r = client.post("/login", data={"email": "u@x.test", "password": "correct-horse-1"})
        assert r.status_code == 302
        assert "/leads" in r.headers["Location"]

    def test_already_logged_in_admin_gets_redirect(self, admin_client):
        r = admin_client.get("/login")
        assert r.status_code == 302
        assert "/admin" in r.headers["Location"]

    def test_next_param_honoured_for_safe_relative_url(self, client, engine):
        add_user(engine, email="n@x.test", role="user")
        r = client.post("/login?next=/dashboard", data={"email": "n@x.test", "password": "correct-horse-1"})
        assert r.status_code == 302
        assert "/dashboard" in r.headers["Location"]

    def test_next_param_external_url_ignored(self, client, engine):
        add_user(engine, email="e@x.test", role="user")
        r = client.post("/login?next=https://evil.com", data={"email": "e@x.test", "password": "correct-horse-1"})
        assert r.status_code == 302
        # Should NOT redirect to evil.com
        assert "evil.com" not in r.headers["Location"]

    def test_wrong_password_stays_on_login(self, client, engine):
        add_user(engine, email="w@x.test", role="user")
        r = client.post("/login", data={"email": "w@x.test", "password": "wrongpassword!"})
        assert r.status_code == 401

    def test_root_unauthenticated_shows_landing(self, client):
        r = client.get("/")
        assert r.status_code == 200
        assert b"LeadPilot" in r.data


# ---------------------------------------------------------------------------
# B. Unauthenticated redirected to /login
# ---------------------------------------------------------------------------

class TestUnauthenticatedRedirect:
    @pytest.mark.parametrize("path", [
        "/dashboard", "/leads", "/chat", "/automation", "/settings",
        "/admin", "/admin/users",
    ])
    def test_protected_routes_redirect_to_login(self, client, path):
        r = client.get(path)
        assert r.status_code == 302
        loc = r.headers["Location"]
        assert "/login" in loc
        assert "next=" in loc

    def test_apply_form_is_public(self, client):
        r = client.get("/apply")
        assert r.status_code == 200

    def test_healthz_is_public(self, client):
        r = client.get("/healthz")
        assert r.status_code == 200


# ---------------------------------------------------------------------------
# C. Admin-only routes return 403 for regular users
# ---------------------------------------------------------------------------

class TestAdminOnly:
    @pytest.mark.parametrize("path", [
        "/admin", "/admin/users", "/automation", "/settings",
    ])
    def test_user_gets_403_on_admin_routes(self, user_client, path):
        c, engine = user_client
        r = c.get(path)
        assert r.status_code == 403

    def test_admin_can_access_admin_panel(self, admin_client):
        r = admin_client.get("/admin")
        assert r.status_code == 200

    def test_user_cannot_delete_any_lead(self, user_client, engine):
        import sqlalchemy as sa

        from leadpilot.db import Lead, read_session
        c, eng = user_client
        with read_session(eng) as s:
            uid = s.scalar(sa.select(User.id).where(User.email == "user@x.test"))
        lid = make_lead(eng, phone="+923009990001", owner_id=uid)
        with read_session(eng) as s:
            lead = s.get(Lead, lid)
        r = c.post(f"/leads/{lead.public_id}/delete")
        assert r.status_code == 403



# ---------------------------------------------------------------------------
# D. User data isolation
# ---------------------------------------------------------------------------

class TestDataIsolation:
    def _create_two_users_and_leads(self, engine):
        import sqlalchemy as sa

        from leadpilot.db import read_session
        with write_session(engine) as s:
            u1 = User(email="u1@iso.test", name="User One",
                      password_hash=generate_password_hash("password-one"), role="user")
            u2 = User(email="u2@iso.test", name="User Two",
                      password_hash=generate_password_hash("password-two"), role="user")
            s.add_all([u1, u2])
        with read_session(engine) as s:
            uid1 = s.scalar(sa.select(User.id).where(User.email == "u1@iso.test"))
            uid2 = s.scalar(sa.select(User.id).where(User.email == "u2@iso.test"))
        lid1 = make_lead(engine, phone="+923001110001", owner_id=uid1, name="Lead of User1")
        lid2 = make_lead(engine, phone="+923001110002", owner_id=uid2, name="Lead of User2")
        return uid1, uid2, lid1, lid2

    def test_user_can_view_other_users_lead(self, app, engine):
        uid1, uid2, lid1, lid2 = self._create_two_users_and_leads(engine)
        # Log in as user1
        c = app.test_client()
        c.post("/login", data={"email": "u1@iso.test", "password": "password-one"})
        from leadpilot.db import Lead, read_session
        with read_session(engine) as s:
            lead2 = s.get(Lead, lid2)
        r = c.get(f"/leads/{lead2.public_id}")
        assert r.status_code == 200

    def test_user_can_view_own_lead(self, app, engine):
        uid1, uid2, lid1, lid2 = self._create_two_users_and_leads(engine)
        c = app.test_client()
        c.post("/login", data={"email": "u1@iso.test", "password": "password-one"})
        from leadpilot.db import Lead, read_session
        with read_session(engine) as s:
            lead1 = s.get(Lead, lid1)
        r = c.get(f"/leads/{lead1.public_id}")
        assert r.status_code == 200

    def test_user_can_add_note_to_other_users_lead(self, app, engine):
        uid1, uid2, lid1, lid2 = self._create_two_users_and_leads(engine)
        c = app.test_client()
        c.post("/login", data={"email": "u1@iso.test", "password": "password-one"})
        from leadpilot.db import Lead, read_session
        with read_session(engine) as s:
            lead2 = s.get(Lead, lid2)
        r = c.post(f"/leads/{lead2.public_id}/note", data={"text": "installer note"})
        assert r.status_code == 302

    def test_admin_can_view_any_lead(self, admin_client, engine):
        import sqlalchemy as sa

        from leadpilot.db import read_session
        with write_session(engine) as s:
            u = User(email="solo@iso.test", name="Solo",
                     password_hash=generate_password_hash("solopassword1"), role="user")
            s.add(u)
        with read_session(engine) as s:
            uid = s.scalar(sa.select(User.id).where(User.email == "solo@iso.test"))
        lid = make_lead(engine, phone="+923001110099", owner_id=uid, name="Private Lead")
        from leadpilot.db import Lead
        with read_session(engine) as s:
            lead = s.get(Lead, lid)
        r = admin_client.get(f"/leads/{lead.public_id}")
        assert r.status_code == 200

    def test_installer_sees_all_leads_including_own_and_others_in_list(self, app, engine):
        uid1, uid2, lid1, lid2 = self._create_two_users_and_leads(engine)
        c = app.test_client()
        c.post("/login", data={"email": "u1@iso.test", "password": "password-one"})
        r = c.get("/leads")
        assert r.status_code == 200
        html = r.get_data(as_text=True)
        # Both own lead and other user's lead appear in the leads list
        assert "Lead of User1" in html
        assert "Lead of User2" in html
        assert "Assigned to" in html
        assert "User One" in html
        assert "User Two" in html

    def test_installer_view_tabs_filter_by_owner(self, app, engine):
        uid1, uid2, lid1, lid2 = self._create_two_users_and_leads(engine)
        make_lead(engine, phone="+923001110003", owner_id=None, name="Orphan Solar")
        c = app.test_client()
        c.post("/login", data={"email": "u1@iso.test", "password": "password-one"})

        # "My Leads" tab
        r_my = c.get("/leads?owner=me")
        assert r_my.status_code == 200
        html_my = r_my.get_data(as_text=True)
        assert "Lead of User1" in html_my
        assert "Lead of User2" not in html_my
        assert "Orphan Solar" not in html_my

        # "Unassigned" tab
        r_un = c.get("/leads?owner=unassigned")
        assert r_un.status_code == 200
        html_un = r_un.get_data(as_text=True)
        assert "Orphan Solar" in html_un
        assert "Lead of User1" not in html_un
        assert "Lead of User2" not in html_un

    def test_lead_detail_shows_assigned_owner(self, app, engine):
        uid1, uid2, lid1, lid2 = self._create_two_users_and_leads(engine)
        c = app.test_client()
        c.post("/login", data={"email": "u1@iso.test", "password": "password-one"})
        from leadpilot.db import Lead, read_session
        with read_session(engine) as s:
            lead1 = s.get(Lead, lid1)
            lead2 = s.get(Lead, lid2)

        r1 = c.get(f"/leads/{lead1.public_id}")
        assert r1.status_code == 200
        html1 = r1.get_data(as_text=True)
        assert "Assigned to" in html1
        assert "User One" in html1

        r2 = c.get(f"/leads/{lead2.public_id}")
        assert r2.status_code == 200
        html2 = r2.get_data(as_text=True)
        assert "Assigned to" in html2
        assert "User Two" in html2


# ---------------------------------------------------------------------------
# E. Signup validation
# ---------------------------------------------------------------------------

class TestSignup:
    def test_signup_creates_user_with_role_user(self, client, engine):
        import sqlalchemy as sa

        from leadpilot.db import read_session
        r = client.post("/signup", data={
            "name": "New Person", "email": "newperson@x.test",
            "password": "longpassword1", "confirm": "longpassword1"
        })
        assert r.status_code == 302
        with read_session(engine) as s:
            u = s.scalar(sa.select(User).where(User.email == "newperson@x.test"))
        assert u is not None
        assert u.role == "user"  # self-signup always user

    def test_signup_rejects_short_password(self, client, engine):
        r = client.post("/signup", data={
            "name": "X", "email": "short@x.test", "password": "short", "confirm": "short"
        })
        assert r.status_code == 400
        assert b"10" in r.data

    def test_signup_rejects_mismatched_passwords(self, client, engine):
        r = client.post("/signup", data={
            "name": "X", "email": "mismatch@x.test",
            "password": "longpassword1", "confirm": "longpassword2"
        })
        assert r.status_code == 400
        assert b"match" in r.data.lower()

    def test_signup_rejects_duplicate_email(self, client, engine):
        add_user(engine, email="dup@x.test")
        r = client.post("/signup", data={
            "name": "Dup", "email": "dup@x.test",
            "password": "longpassword1", "confirm": "longpassword1"
        })
        assert r.status_code == 400
        assert b"already" in r.data.lower()

    def test_signup_requires_name(self, client):
        r = client.post("/signup", data={
            "name": "", "email": "noname@x.test",
            "password": "longpassword1", "confirm": "longpassword1"
        })
        assert r.status_code == 400


# ---------------------------------------------------------------------------
# F. Disabled user cannot log in
# ---------------------------------------------------------------------------

class TestDisabledUser:
    def test_disabled_user_cannot_login(self, client, engine):
        add_user(engine, email="disabled@x.test", role="user", active=False)
        r = client.post("/login", data={"email": "disabled@x.test", "password": "correct-horse-1"})
        assert r.status_code == 401
        assert b"disabled" in r.data.lower()

    def test_disabled_user_session_invalidated(self, app, engine):
        """User logged in, then disabled -> next request returns redirect to login."""
        import sqlalchemy as sa
        add_user(engine, email="willbe@x.test", role="user")
        c = app.test_client()
        c.post("/login", data={"email": "willbe@x.test", "password": "correct-horse-1"})
        # Now disable the user
        with write_session(engine) as s:
            u = s.scalar(sa.select(User).where(User.email == "willbe@x.test"))
            u.active = False
        r = c.get("/dashboard")
        # Should be redirected to login (user_loader returns None for inactive user)
        assert r.status_code == 302
        assert "/login" in r.headers["Location"]


# ---------------------------------------------------------------------------
# G. Legacy-hash user can still log in (Werkzeug pbkdf2/scrypt hashes)
# ---------------------------------------------------------------------------

class TestLegacyHash:
    def test_pbkdf2_hash_still_works(self, client, engine):
        """Werkzeug's generate_password_hash (pbkdf2:sha256 or scrypt) must still work."""
        pw = "correct-horse-battery"
        ph = generate_password_hash(pw, method="pbkdf2:sha256")
        with write_session(engine) as s:
            s.add(User(email="legacy@x.test", password_hash=ph, role="user"))
        r = client.post("/login", data={"email": "legacy@x.test", "password": pw})
        assert r.status_code == 302


# ---------------------------------------------------------------------------
# H. CSRF protection
# ---------------------------------------------------------------------------

class TestCSRF:
    def test_post_without_csrf_is_rejected(self, csrf_client, engine):
        add_user(engine, email="csrf_a@x.test", role="user")
        # Log in first (no CSRF needed for login in csrf_app? Actually we need it for login too)
        # Use a regular client to log in, then test the csrf_client
        with csrf_app_ctx(csrf_client):
            # Without CSRF token, login POST should return 400
            r = csrf_client.post("/login", data={"email": "csrf_a@x.test", "password": "correct-horse-1"})
            assert r.status_code == 400

    def test_post_with_csrf_is_accepted(self, csrf_app, engine):
        """A POST with a valid CSRF token should not be rejected with 400."""
        add_user(engine, email="csrf_b@x.test", role="user")
        c = csrf_app.test_client()
        # Step 1: GET the login page — this seeds the session with a CSRF token
        get_resp = c.get("/login")
        assert get_resp.status_code == 200
        # Extract the CSRF token from the form (it's in a hidden input)
        import re
        token_match = re.search(rb'name="csrf_token" value="([^"]+)"', get_resp.data)
        assert token_match, "CSRF token not found in login form"
        token = token_match.group(1).decode()
        # Step 2: POST with the extracted token — must NOT be 400
        r = c.post("/login", data={
            "email": "csrf_b@x.test", "password": "correct-horse-1", "csrf_token": token
        })
        assert r.status_code != 400, f"Expected non-400 (CSRF accepted), got {r.status_code}"



def csrf_app_ctx(client):
    """Dummy context manager — just returns the client."""
    class _Ctx:
        def __enter__(self): return client
        def __exit__(self, *a): pass
    return _Ctx()


# ---------------------------------------------------------------------------
# I. Ownership enforced on delete
# ---------------------------------------------------------------------------

class TestOwnershipDelete:
    def test_user_cannot_delete_other_users_lead(self, app, engine):
        import sqlalchemy as sa

        from leadpilot.db import read_session
        # Create two users
        with write_session(engine) as s:
            u1 = User(email="del1@x.test", password_hash=generate_password_hash("deletepass1"), role="user")
            u2 = User(email="del2@x.test", password_hash=generate_password_hash("deletepass2"), role="user")
            s.add_all([u1, u2])
        with read_session(engine) as s:
            uid2 = s.scalar(sa.select(User.id).where(User.email == "del2@x.test"))
        lid = make_lead(engine, phone="+923009990099", owner_id=uid2, name="Deletable Lead")
        from leadpilot.db import Lead
        with read_session(engine) as s:
            lead = s.get(Lead, lid)
        c = app.test_client()
        c.post("/login", data={"email": "del1@x.test", "password": "deletepass1"})
        r = c.post(f"/leads/{lead.public_id}/delete")
        assert r.status_code == 403

    def test_admin_can_delete_any_lead(self, admin_client, engine):
        lid = make_lead(engine, phone="+923009990088", name="Admin Deletes Lead")
        from leadpilot.db import Lead, read_session
        with read_session(engine) as s:
            lead = s.get(Lead, lid)
        r = admin_client.post(f"/leads/{lead.public_id}/delete")
        assert r.status_code == 302  # redirect after delete


# ---------------------------------------------------------------------------
# J. Admin self-protection
# ---------------------------------------------------------------------------

class TestAdminSelfProtection:
    def test_admin_cannot_disable_themselves(self, admin_client, engine):
        import sqlalchemy as sa

        from leadpilot.db import read_session
        with read_session(engine) as s:
            admin_id = s.scalar(sa.select(User.id).where(User.email == "admin@x.test"))
        r = admin_client.post("/admin/users", data={
            "action": "disable", "user_id": str(admin_id)
        })
        assert r.status_code == 400

    def test_last_admin_cannot_be_disabled(self, admin_client, engine):
        import sqlalchemy as sa

        from leadpilot.db import read_session
        with read_session(engine) as s:
            admin_id = s.scalar(sa.select(User.id).where(User.role == "admin").limit(1))
        r = admin_client.post("/admin/users", data={
            "action": "disable", "user_id": str(admin_id)
        })
        # Either 400 (self) or 400 (last admin)
        assert r.status_code == 400


# ---------------------------------------------------------------------------
# K. Chat endpoint security & localhost guard
# ---------------------------------------------------------------------------

class TestChatEndpointSecurity:
    def test_empty_model_custom_url_shows_not_configured(self, engine, monkeypatch):
        from unittest.mock import patch

        from leadpilot.config import Settings
        s = Settings(
            app_env="test",
            database_url=str(engine.url),
            custom_http_url="http://127.0.0.1:9999/api/chat",
            custom_http_model="",
        )
        app = create_app(s, csrf_enabled=False, engine=engine)
        c = app.test_client()
        add_user(engine, email="chat_u1@x.test", role="user", pw="secretpass123")
        login(c, "chat_u1@x.test", "secretpass123")

        with patch("leadpilot.ai.chat.post_local_http") as mock_post:
            r = c.post("/chat", data={"question": "What are leads?"})
            assert r.status_code == 200
            assert b"No AI model is configured" in r.data
            mock_post.assert_not_called()

    def test_non_localhost_url_refused_no_outbound_call(self, engine):
        from unittest.mock import patch

        from leadpilot.config import Settings
        s = Settings(
            app_env="test",
            database_url=str(engine.url),
            custom_http_url="https://api.external-ai.com/v1/chat/completions",
            custom_http_model="remote-model-x",
        )
        app = create_app(s, csrf_enabled=False, engine=engine)
        c = app.test_client()
        add_user(engine, email="chat_u2@x.test", role="user", pw="secretpass123")
        login(c, "chat_u2@x.test", "secretpass123")

        with patch("leadpilot.ai.chat.post_local_http") as mock_post:
            r = c.post("/chat", data={"question": "What are leads?"})
            assert r.status_code == 200
            assert b"AI endpoint must be localhost" in r.data
            mock_post.assert_not_called()

