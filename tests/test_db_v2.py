"""Alembic upgrade/downgrade, backups and full-text search."""
import sqlite3

from alembic import command

from leadpilot import db
from tests.conftest import make_lead


def q(path, sql, *args):
    c = sqlite3.connect(path)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def match(path, term):
    return [r[0] for r in q(path, "SELECT rowid FROM leads_fts WHERE leads_fts MATCH ?", f'"{term}"')]


def test_upgrade_old_db_backs_up_once_and_indexes_existing_rows(engine):
    path = engine.url.database
    lead_id = make_lead(engine, message="مجھے سولر چاہیے rooftop")
    db.init_db(engine)  # the fixture database predates Alembic, so this is an upgrade
    db.init_db(engine)
    backups = list(db.Path(path).parent.glob("backups/*.db"))
    assert len(backups) == 1
    assert q(backups[0], "SELECT count(*) FROM leads") == [(1,)]  # includes rows still in the WAL
    assert match(path, "oofto") == [lead_id] and match(path, "سولر") == [lead_id]
    assert {r[1] for r in q(path, "PRAGMA index_list(leads)")} >= {"ix_leads_owner", "ix_leads_created"}


def test_fts_follows_updates_and_deletes(engine):
    db.init_db(engine)
    lead_id = make_lead(engine, message="inverter repair")
    with db.write_session(engine) as s:
        s.get(db.Lead, lead_id).message = "battery backup"
    assert match(engine.url.database, "inverter") == [] and match(engine.url.database, "battery") == [lead_id]
    with db.write_session(engine) as s:
        s.delete(s.get(db.Lead, lead_id))
    assert match(engine.url.database, "battery") == []


def test_downgrade_and_upgrade_keep_data(engine):
    db.init_db(engine)
    make_lead(engine)
    cfg = db._alembic_config()
    for target, step in (("base", command.downgrade), ("head", command.upgrade)):
        with engine.connect() as conn, conn.begin():
            cfg.attributes["connection"] = conn
            step(cfg, target)
        assert q(engine.url.database, "SELECT count(*) FROM leads") == [(1,)]


def test_search_page_uses_fts_and_survives_quotes(admin_client, engine):
    make_lead(engine, name="Zubair Quote", message="need panels")
    assert b"Zubair Quote" in admin_client.get("/leads?q=ubai").data
    assert admin_client.get('/leads?q=a"b*(').status_code == 200
