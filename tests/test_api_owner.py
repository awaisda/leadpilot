"""Anonymous intake: where a new lead goes and what the caller learns."""
import sqlalchemy as sa

from leadpilot.db import Lead, Notification, User, read_session, write_session


def post(client, phone, city=None):
    return client.post("/api/leads", json={"name": "A", "phone": phone, "message": "msg", "consent": True, "city": city})


def owner_of(engine, public_id):
    with read_session(engine) as s:
        return s.scalar(sa.select(Lead.owner_id).where(Lead.public_id == public_id))


def test_assignment_default_city_then_pool(client, engine, monkeypatch):
    with write_session(engine) as s:
        s.add(User(email="boss@api.test", password_hash="h", role="admin"))
        s.add(User(email="multan@api.test", password_hash="h", role="user", city="Multan"))
        s.add(User(email="default@api.test", password_hash="h", role="user"))
    with read_session(engine) as s:
        ids = dict(s.execute(sa.select(User.email, User.id)).all())

    r = post(client, "+923001111111", "multan")
    assert r.status_code == 201 and r.json["tracking_code"]
    assert owner_of(engine, r.json["lead_id"]) == ids["multan@api.test"]
    assert owner_of(engine, post(client, "+923001111112", "Quetta").json["lead_id"]) is None

    monkeypatch.setenv("LEADPILOT_DEFAULT_OWNER_EMAIL", "default@api.test")
    assert owner_of(engine, post(client, "+923002222222").json["lead_id"]) == ids["default@api.test"]
    with read_session(engine) as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(Notification).where(
            Notification.user_id == ids["boss@api.test"])) == 3


def test_repeat_enquiry_reveals_no_ids(client):
    assert post(client, "+923003333333").status_code == 201
    r = post(client, "+923003333333")
    assert r.status_code == 200 and r.json == {"status": "received"}


def test_tracking_needs_code_and_phone(client):
    code = post(client, "+923004444567").json["tracking_code"]
    assert client.post("/track", data={"code": code, "phone4": "0000"}).status_code == 404
    r = client.post("/track", data={"code": code.lower(), "phone4": "4567"})
    assert r.status_code == 200 and b"Received" in r.data
    assert b"+92300" not in r.data
