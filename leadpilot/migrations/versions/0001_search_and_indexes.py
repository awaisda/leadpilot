"""Full-text search over leads and the indexes the legacy ALTER TABLE path never created.

Idempotent: on a fresh database create_all() has already made the plain indexes.
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = depends_on = None

INDEXES = {"ix_leads_owner": "owner_id", "ix_leads_created": "created_at", "ix_leads_phone": "phone_e164"}
TRIGGERS = ("leads_fts_ai", "leads_fts_ad", "leads_fts_au")

_ADD = "INSERT INTO leads_fts(rowid, name, city, message) VALUES (new.id, new.name, new.city, new.message);"
_DEL = ("INSERT INTO leads_fts(leads_fts, rowid, name, city, message) "
        "VALUES ('delete', old.id, old.name, old.city, old.message);")


def upgrade() -> None:
    for name, column in INDEXES.items():
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON leads ({column})")
    # trigram: substring matching like LIKE '%q%', and it works for Urdu text
    op.execute("CREATE VIRTUAL TABLE IF NOT EXISTS leads_fts USING fts5("
               "name, city, message, content='leads', content_rowid='id', tokenize='trigram')")
    op.execute(f"CREATE TRIGGER IF NOT EXISTS leads_fts_ai AFTER INSERT ON leads BEGIN {_ADD} END")
    op.execute(f"CREATE TRIGGER IF NOT EXISTS leads_fts_ad AFTER DELETE ON leads BEGIN {_DEL} END")
    op.execute("CREATE TRIGGER IF NOT EXISTS leads_fts_au AFTER UPDATE OF name, city, message ON leads "
               f"BEGIN {_DEL} {_ADD} END")
    op.execute("INSERT INTO leads_fts(leads_fts) VALUES ('rebuild')")


def downgrade() -> None:
    for trigger in TRIGGERS:
        op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    op.execute("DROP TABLE IF EXISTS leads_fts")
    # ix_leads_owner belongs to the ORM model, so it stays
    op.execute("DROP INDEX IF EXISTS ix_leads_created")
    op.execute("DROP INDEX IF EXISTS ix_leads_phone")
