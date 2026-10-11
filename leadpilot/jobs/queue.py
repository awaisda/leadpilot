"""Database job queue (SQLite). All SQLite-specific SQL lives here and in db.py."""
from __future__ import annotations

import time

import sqlalchemy as sa

CLAIM_SQL = sa.text("""
UPDATE jobs SET state='running', locked_until=:now + :lease, attempts=attempts+1, worker=:worker
WHERE id = (SELECT id FROM jobs
            WHERE (state='queued' AND run_after <= :now)
               OR (state='running' AND locked_until < :now)
            ORDER BY id LIMIT 1)
RETURNING id, lead_id, attempts
""")

CLAIM_EVENT_SQL = sa.text("""
UPDATE webhook_events SET locked_until=:now + :lease, attempts=attempts+1
WHERE id = (SELECT id FROM webhook_events
            WHERE direction='out' AND status='pending' AND next_attempt_at <= :now
              AND (locked_until IS NULL OR locked_until < :now)
            ORDER BY id LIMIT 1)
RETURNING id, event_id, type, lead_id, attempts
""")


def _claim(engine: sa.Engine, sql, params: dict) -> dict | None:
    with engine.connect().execution_options(lp_immediate=True) as c:
        row = c.execute(sql, params).mappings().first()
        c.commit()
    return dict(row) if row else None


def claim_job(engine: sa.Engine, worker: str, lease_s: float, now: float | None = None) -> dict | None:
    return _claim(engine, CLAIM_SQL, {"now": now if now is not None else time.time(), "lease": lease_s, "worker": worker})


def claim_event(engine: sa.Engine, lease_s: float = 60.0, now: float | None = None) -> dict | None:
    return _claim(engine, CLAIM_EVENT_SQL, {"now": now if now is not None else time.time(), "lease": lease_s})


def retry_job(engine: sa.Engine, job_id: int, error: str, attempts: int, now: float | None = None) -> None:
    now = now if now is not None else time.time()
    with engine.connect().execution_options(lp_immediate=True) as c:
        c.execute(sa.text("UPDATE jobs SET state='queued', locked_until=NULL, run_after=:ra, last_error=:e WHERE id=:id"),
                  {"ra": now + 5 * 2 ** attempts, "e": error[:500], "id": job_id})
        c.commit()


def fail_job(engine: sa.Engine, job_id: int, error: str) -> None:
    with engine.connect().execution_options(lp_immediate=True) as c:
        c.execute(sa.text("UPDATE jobs SET state='failed', locked_until=NULL, last_error=:e WHERE id=:id"),
                  {"e": error[:500], "id": job_id})
        c.commit()
