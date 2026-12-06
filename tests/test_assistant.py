"""Assistant: tool routing, permissions, privacy and failure modes (fake API, no network)."""
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import sqlalchemy as sa

from leadpilot.ai import assistant
from leadpilot.db import User, read_session
from leadpilot.search_cities import find_city
from tests.conftest import add_user, login, make_lead

ADMIN = SimpleNamespace(id=999, role="admin")


@pytest.fixture
def people(engine):
    for email in ("a@x.test", "b@x.test"):
        add_user(engine, email=email, role="user")
    with read_session(engine) as s:
        ids = dict(s.execute(sa.select(User.email, User.id)).all())
    make_lead(engine, phone="+923000000001", name="Ali Mine", owner_id=ids["a@x.test"], message="Lahore home", score=80)
    make_lead(engine, phone="+923000000002", name="Bina Other", owner_id=ids["b@x.test"], message="Lahore shop", score=95)
    return SimpleNamespace(id=ids["a@x.test"], role="user")


def fake_api(tool=None, args=None, content=None, status=200, seen=None):
    def handler(request):
        if seen is not None:
            seen.append(request.content.decode())
        calls = [{"function": {"name": tool, "arguments": json.dumps(args or {})}}] if tool else None
        return httpx.Response(status, json={"choices": [{"message": {"content": content, "tool_calls": calls}}]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def names(result):
    return [i["name"] for c in result["cards"] if c["type"] == "leads" for i in c["items"]]


@pytest.mark.parametrize("question,tool,args", [
    ("how many leads do we have", "lead_statistics", {}),
    ("kitni leads hain", "lead_statistics", {}),
    ("Lahore ki hot leads", "search_leads", {"city": "Lahore", "label": "hot"}),
    ("لاہور کی leads", "search_leads", {"city": "Lahore"}),
    ("highest score lead", "search_leads", {"sort": "score_desc"}),
    ("most cold lead", "search_leads", {"label": "cold", "sort": "score_asc"}),
    ("uncontacted leads", "search_leads", {"uncontacted": True}),
    ("is the worker running", "system_status", {}),
    ("Ali Khan ki detail", "lead_details", {"identifier": "Ali Khan"}),
    ("timeline of Ali Khan?", "lead_activity", {"identifier": "Ali Khan"}),
])
def test_offline_router(question, tool, args):
    assert assistant.offline_plan(question) == (tool, args)


def test_offline_router_ignores_chatter():
    assert assistant.offline_plan("cricketer babar azam") is None
    assert find_city("bahawalpur ki leads") == "Bahawalpur"


def test_installer_never_sees_other_installers_leads(settings, engine, people):
    r = assistant.answer(settings, engine, people, "Lahore ki leads")
    assert r["mode"] == "offline" and names(r) == ["Ali Mine"]
    text, cards = assistant.run_tool(engine, people, "lead_details", {"identifier": "Bina Other"})
    assert cards == [] and "+92" not in text
    assert assistant.run_tool(engine, people, "system_status", {})[1] == []
    assert len(names(assistant.answer(settings, engine, ADMIN, "Lahore ki leads"))) == 2


def test_model_picks_tool_and_never_receives_records(settings, engine, people):
    seen = []
    client = fake_api("search_leads", {"city": "Lahore", "sort": "score_desc"}, seen=seen)
    r = assistant.answer(settings.with_(chat_api_key="k"), engine, ADMIN,
                         "top leads, my number is 0300 1234567 and mail a@b.com", client=client)
    assert r["mode"] == "ai" and names(r)[0] == "Bina Other"
    assert len(seen) == 1 and "Bina Other" not in seen[0] and "1234567" not in seen[0] and "a@b.com" not in seen[0]


@pytest.mark.parametrize("client", [
    fake_api(status=429), fake_api(status=500), fake_api(content=""), fake_api("search_leads", args="not-a-dict"),
    httpx.Client(transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectTimeout("slow")))),
])
def test_api_failures_fall_back_offline(settings, engine, people, client):
    r = assistant.answer(settings.with_(chat_api_key="k"), engine, people, "hot leads", client=client)
    assert r["mode"] == "offline" and r["note"]


def test_unknown_tool_changes_nothing(engine, people):
    text, cards = assistant.run_tool(engine, ADMIN, "delete_lead", {"identifier": "Ali Mine"})
    assert cards == []
    assert assistant.run_tool(engine, ADMIN, "lead_details", {"identifier": "Ali Mine"})[1]


def test_endpoint_history_and_clear(client, engine):
    add_user(engine, email="c@x.test", role="user")
    login(client, "c@x.test", "correct-horse-1")
    assert client.post("/api/chat", json={"question": ""}).status_code == 400
    assert client.post("/api/chat", json={"question": 5}).status_code == 400
    r = client.post("/api/chat", json={"question": "kitni leads hain"})
    assert r.status_code == 200 and r.json["ok"] and r.json["cards"][0]["type"] == "stats"
    assert b"kitni leads hain" in client.get("/chat").data
    client.post("/chat/clear")
    assert b"kitni leads hain" not in client.get("/chat").data


def test_chat_script_renders_safely():
    script = (Path(assistant.__file__).parents[1] / "web" / "static" / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in script and "textContent" in script and "X-CSRFToken" in script


def test_n8n_workflows_are_consistent():
    files = sorted((Path(__file__).parents[1] / "n8n" / "workflows").glob("W*.json"))
    assert len(files) == 5
    for f in files:
        flow = json.loads(f.read_text(encoding="utf-8"))
        known = {n["name"] for n in flow["nodes"]}
        for source, outs in flow["connections"].items():
            assert source in known
            assert all(link["node"] in known for out in outs["main"] for link in out), f.name


def test_sla_alert_is_raised_once(settings, engine, scorer_file):
    from leadpilot.db import Notification
    from leadpilot.jobs.worker import Worker
    add_user(engine, email="boss@x.test", role="admin")
    make_lead(engine, created_ago_min=500)
    worker = Worker(settings, engine, adapters=[])
    worker.housekeeping()
    worker.housekeeping()
    with read_session(engine) as s:
        assert len(s.scalars(sa.select(Notification)).all()) == 1


def test_orphaned_pending_lead_is_queued_once(settings, engine, scorer_file):
    from leadpilot.db import Job, Lead, write_session
    from leadpilot.jobs.worker import Worker
    lead_id = make_lead(engine, phone="+923000000009")
    with write_session(engine) as s:
        s.execute(sa.delete(Job))
        s.get(Lead, lead_id).analysis_state = "pending"
    worker = Worker(settings, engine, adapters=[])
    worker.housekeeping()
    worker.housekeeping()
    with read_session(engine) as s:
        assert [j.lead_id for j in s.scalars(sa.select(Job))] == [lead_id]


def test_offline_router_question_set():
    from tests.chat_eval import score
    assert score() == []


def test_live_eval_runner_scores_replies(settings, monkeypatch):
    from tests import chat_eval
    monkeypatch.setattr(chat_eval, "CASES", [("q1", "search_leads", {"city": "Lahore"}), ("q2", None, {})])
    client = fake_api("search_leads", {"query": "Lahore", "limit": 5})
    misses = chat_eval.live(settings.with_(chat_api_key="k"), client=client, pause=0)
    assert [m[0] for m in misses] == ["q2"]


@pytest.mark.parametrize("text", ["10 kW is hafte lagwana hai", "install this week please", "اس ہفتے سولر لگوانا ہے"])
def test_this_week_is_immediate(text):
    from leadpilot.ai.cues import detect_urgency
    assert detect_urgency(text)[0] == "immediate"


def test_model_arguments_are_normalised(engine, people):
    cards = assistant.run_tool(engine, ADMIN, "search_leads", {"city": "لاہور", "created_within_days": 0})[1]
    assert names({"cards": cards})
