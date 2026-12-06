"""Alembic environment. Run only through leadpilot.db.init_db (it passes an open connection)."""
from alembic import context

context.configure(connection=context.config.attributes["connection"])
with context.begin_transaction():
    context.run_migrations()
