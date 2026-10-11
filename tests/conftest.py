from __future__ import annotations

import json
import sys
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from leadpilot.app import create_app  # noqa: E402
from leadpilot.config import Settings  # noqa: E402
from leadpilot.db import (  # noqa: E402
    Lead,
    LeadAnalysis,
    LeadScore,
    User,
    create_all,
    make_engine,
    migrate_schema,
    utcnow,
    write_session,
)
from leadpilot.scoring.model import train_and_save  # noqa: E402

GOOD = {"language": "roman_ur", "intent": "purchase", "urgency": "within_month", "budget_signal": "medium",
        "property_type": "home", "monthly_bill_pkr": 25000, "system_size_kw": None, "city": "Lahore", "red_flags": [],
        "summary": "Homeowner wants solar this month.", "suggested_action": "call_today", "confidence": "high"}
WORST = {**GOOD, "language": "en", "urgency": "immediate", "budget_signal": "high", "property_type": "factory",
         "monthly_bill_pkr": 500000, "city": "Karachi", "red_flags": [], "suggested_action": "call_now"}


@pytest.fixture(scope="session")
def scorer_file(tmp_path_factory) -> str:
    p = tmp_path_factory.mktemp("scorer") / "scorer.joblib"
    train_and_save(p, n=3000)
    return str(p)


@pytest.fixture
def settings(tmp_path, scorer_file) -> Settings:
    return Settings(app_env="test", database_url=f"sqlite:///{tmp_path}/t.db", ratelimit_enabled=False,
                    hmac_secret="test-hmac-secret", hmac_secret_previous="old-hmac-secret", internal_token="test-token",
                    scorer_path=scorer_file, model_timeout_s=1.0, base_url="http://lp.test")


@pytest.fixture
def engine(settings):
    e = make_engine(settings.database_url)
    create_all(e)
    migrate_schema(e)
    return e


@pytest.fixture
def app(settings, engine):
    return create_app(settings, csrf_enabled=False, engine=engine)


@pytest.fixture
def client(app):
    return app.test_client()


# ---------------------------------------------------------------------------
# user helpers
# ---------------------------------------------------------------------------

def add_user(engine, email="admin@x.test", role="admin", pw="correct-horse-1", name="Admin User", active=True):
    with write_session(engine) as s:
        s.add(User(email=email, name=name, password_hash=generate_password_hash(pw), role=role, active=active))
    return email, pw


def login(client, email, pw):
    return client.post("/login", data={"email": email, "password": pw})


@pytest.fixture
def admin_client(app, engine):
    c = app.test_client()
    email, pw = add_user(engine)
    assert login(c, email, pw).status_code == 302
    return c


@pytest.fixture
def user_client(app, engine):
    """A logged-in regular user."""
    c = app.test_client()
    email, pw = add_user(engine, email="user@x.test", role="user", name="Regular User")
    assert login(c, email, pw).status_code == 302
    return c, engine


# ---------------------------------------------------------------------------
# lead helpers
# ---------------------------------------------------------------------------

def make_lead(engine, *, phone="+923001234567", status="new", label="hot", score=90, created_ago_min=120,
              analyzed=True, name="Test Lead", message="solar please", email=None, contacted_at=None,
              owner_id=None) -> int:
    now = utcnow()
    with write_session(engine) as s:
        lead = Lead(name=name, phone_e164=phone, message=message, consent_at=now, source="api", status=status,
                    analysis_state="done" if analyzed else "pending",
                    needs_review=False,
                    score=score if analyzed else None, label=label if analyzed else None,
                    created_at=now - timedelta(minutes=created_ago_min), email=email,
                    contacted_at=contacted_at, owner_id=owner_id)
        s.add(lead)
        s.flush()
        if analyzed:
            s.add(LeadAnalysis(lead_id=lead.id, source="rules", extraction=GOOD, summary="Test summary",
                               suggested_action="call_now"))
            s.add(LeadScore(lead_id=lead.id, score=score, label=label, p_hot=0.9))
        return lead.id


# ---------------------------------------------------------------------------
# fake model server
# ---------------------------------------------------------------------------

class ModelServer:
    """Fake Ollama-style /api/chat endpoint with switchable behaviour."""

    def __init__(self):
        self.mode = "ok"
        self.calls = 0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.calls += 1
                m = outer.mode
                if m == "500":
                    self.send_response(500); self.end_headers(); return
                if m == "slow":
                    time.sleep(2.5)
                payload = {"ok": GOOD, "slow": GOOD, "worst": WORST, "ground_bad": {**GOOD, "monthly_bill_pkr": 90000},
                           "bad_schema": {**GOOD, "language": "klingon"}, "uppercase": {**GOOD, "urgency": "IMMEDIATE"}}.get(m)
                if m == "bad_json":
                    content = "not json {"
                elif m == "huge":
                    content = json.dumps({**GOOD, "summary": "x" * 200_000})
                else:
                    content = json.dumps(payload)
                out = json.dumps({"message": {"content": content}}).encode()
                try:
                    self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers()
                    self.wfile.write(out)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/api/chat"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


@pytest.fixture
def model_server():
    m = ModelServer()
    yield m
    m.close()
