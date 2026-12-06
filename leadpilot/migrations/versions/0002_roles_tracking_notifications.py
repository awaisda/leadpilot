"""Installer city, customer tracking code, site visit and quote. New tables come from create_all()."""
import secrets

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = depends_on = None

COLUMNS = {"users": {"city": "VARCHAR(60)"},
           "leads": {"tracking_code": "VARCHAR(16)", "visit_at": "DATETIME", "quote_amount": "INTEGER"}}


def upgrade() -> None:
    conn = op.get_bind()
    for table, columns in COLUMNS.items():
        have = {r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in have:
                op.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    for (lead_id,) in conn.exec_driver_sql("SELECT id FROM leads WHERE tracking_code IS NULL").fetchall():
        conn.execute(sa.text("UPDATE leads SET tracking_code=:c WHERE id=:i"),
                     {"c": secrets.token_hex(5).upper(), "i": lead_id})
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_tracking ON leads (tracking_code)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_leads_tracking")
    # the added columns are nullable and harmless to older code, so they stay
