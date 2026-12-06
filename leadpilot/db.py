"""SQLite engine, UTC datetime type, ORM models, session helpers.

Rules that keep SQLite safe here:
* WAL + busy_timeout, foreign keys ON.
* Every transaction starts with an explicit BEGIN (SQLAlchemy "begin" event).
  Write paths use BEGIN IMMEDIATE (write_session) so a read-then-write sequence cannot fail with
  SQLITE_BUSY_SNAPSHOT.
* NEVER call a model, an HTTP endpoint or sleep inside write_session.
"""
from __future__ import annotations

import logging
import secrets
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from flask_login import UserMixin
from sqlalchemy import ForeignKey, Index, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

log = logging.getLogger("leadpilot.db")

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def utcnow() -> datetime:
    return datetime.now(UTC)


def new_tracking_code() -> str:
    return secrets.token_hex(5).upper()


def new_uuid() -> str:
    return str(uuid.uuid4())


VALID_ROLES = {"admin", "user"}


class UTCDateTime(sa.types.TypeDecorator):
    """Stores UTC (naive in SQLite), returns timezone-aware UTC datetimes."""

    impl = sa.DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime not allowed; use timezone-aware UTC")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return None if value is None else value.replace(tzinfo=UTC)


# ---------------------------------------------------------------------------
# engine
# ---------------------------------------------------------------------------

def make_engine(url: str) -> sa.Engine:
    if not url.startswith("sqlite"):
        raise RuntimeError("Only SQLite is supported in this phase (see docs: later move = jobs/queue.py + this file)")
    if sqlite3.sqlite_version_info < (3, 35):
        raise RuntimeError(f"SQLite >= 3.35 required (UPDATE ... RETURNING); found {sqlite3.sqlite_version}")
    path = url.split("///", 1)[1] if "///" in url else ""
    if path and path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    engine = sa.create_engine(url, connect_args={"timeout": 15, "check_same_thread": False})

    @sa.event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _rec):
        dbapi_conn.isolation_level = None  # we emit BEGIN ourselves
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()
        
        try:
            import sqlite_vec
            dbapi_conn.enable_load_extension(True)
            sqlite_vec.load(dbapi_conn)
            dbapi_conn.enable_load_extension(False)
        except Exception as e:
            log.warning("sqlite-vec could not be loaded: %s", e)

    @sa.event.listens_for(engine, "begin")
    def _on_begin(conn):
        if conn.get_execution_options().get("lp_immediate"):
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            conn.exec_driver_sql("BEGIN")

    return engine


# ---------------------------------------------------------------------------
# sessions
# ---------------------------------------------------------------------------

@contextmanager
def read_session(engine: sa.Engine) -> Iterator[Session]:
    s = Session(engine, expire_on_commit=False)
    try:
        yield s
    finally:
        s.close()


@contextmanager
def write_session(engine: sa.Engine) -> Iterator[Session]:
    """One short atomic write transaction (BEGIN IMMEDIATE)."""
    s = Session(engine, expire_on_commit=False)
    try:
        s.connection(execution_options={"lp_immediate": True})
        yield s
        s.commit()
    except BaseException:
        s.rollback()
        raise
    finally:
        s.close()


# ---------------------------------------------------------------------------
# ORM models
# ---------------------------------------------------------------------------

class Base(DeclarativeBase):
    pass


OPEN_STATUSES = ("new", "contacted", "quoted")
OPEN_WHERE = text("status IN ('new','contacted','quoted')")


class User(Base, UserMixin):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(sa.String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(sa.String(300))
    # role validated in code (not DB CHECK) so SQLite can freely migrate
    role: Mapped[str] = mapped_column(sa.String(10), default="user")
    name: Mapped[str | None] = mapped_column(sa.String(100))
    active: Mapped[bool] = mapped_column(sa.Boolean, default=True)
    city: Mapped[str | None] = mapped_column(sa.String(60))  # installers: used for auto-assignment

    def is_active(self):  # flask-login hook
        return bool(self.active)


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(sa.String(36), unique=True, default=new_uuid)
    name: Mapped[str] = mapped_column(sa.String(100))
    phone_e164: Mapped[str] = mapped_column(sa.String(20))
    email: Mapped[str | None] = mapped_column(sa.String(200))
    city: Mapped[str | None] = mapped_column(sa.String(60))
    property_type: Mapped[str | None] = mapped_column(sa.String(10))
    bill_band: Mapped[str | None] = mapped_column(sa.String(10))
    message: Mapped[str] = mapped_column(sa.Text)
    consent_at: Mapped[datetime] = mapped_column(UTCDateTime)
    source: Mapped[str] = mapped_column(sa.String(10), default="api")
    status: Mapped[str] = mapped_column(sa.String(10), default="new")
    analysis_state: Mapped[str] = mapped_column(sa.String(10), default="pending")
    needs_review: Mapped[bool] = mapped_column(default=False)
    score: Mapped[int | None]
    label: Mapped[str | None] = mapped_column(sa.String(5))
    # owner_id: nullable — NULL means admin-owned / pre-migration
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    owner: Mapped[User | None] = relationship("User", foreign_keys=[owner_id])
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    analyzed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    contacted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    escalated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    tracking_code: Mapped[str | None] = mapped_column(sa.String(16), default=new_tracking_code)
    visit_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    quote_amount: Mapped[int | None]
    __table_args__ = (
        sa.CheckConstraint("status IN ('new','contacted','quoted','won','lost')", name="ck_leads_status"),
        sa.CheckConstraint("analysis_state IN ('pending','done')", name="ck_leads_astate"),
        sa.CheckConstraint("label IS NULL OR label IN ('hot','warm','cold')", name="ck_leads_label"),
        sa.CheckConstraint("property_type IS NULL OR property_type IN ('home','shop','factory','farm')", name="ck_leads_prop"),
        sa.CheckConstraint("bill_band IS NULL OR bill_band IN ('under_10k','10_20k','20_40k','40_80k','over_80k')", name="ck_leads_band"),
        Index("uq_leads_open_phone", "phone_e164", unique=True, sqlite_where=OPEN_WHERE),
        Index("ix_leads_list", "status", "label", "created_at"),
        Index("ix_leads_pending", "created_at", sqlite_where=text("analysis_state = 'pending'")),
        Index("ix_leads_owner", "owner_id"),
        Index("ix_leads_created", "created_at"),
        Index("ix_leads_phone", "phone_e164"),
        Index("uq_leads_tracking", "tracking_code", unique=True),
    )


class ChatMessage(Base):
    """Per-user question/answer history from the 'Ask the model' feature."""
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(sa.String(10))   # 'user' | 'assistant'
    content: Mapped[str] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (
        sa.CheckConstraint("role IN ('user','assistant')", name="ck_chat_role"),
        Index("ix_chat_user", "user_id", "created_at"),
    )


class LeadAnalysis(Base):
    __tablename__ = "lead_analyses"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), unique=True)
    source: Mapped[str] = mapped_column(sa.String(30))
    extraction: Mapped[dict] = mapped_column(sa.JSON)
    summary: Mapped[str] = mapped_column(sa.Text, default="")
    suggested_action: Mapped[str] = mapped_column(sa.String(20), default="nurture")
    model: Mapped[str] = mapped_column(sa.String(120), default="")
    prompt_version: Mapped[str] = mapped_column(sa.String(20), default="")
    schema_version: Mapped[str] = mapped_column(sa.String(10), default="")
    trail: Mapped[list] = mapped_column(sa.JSON, default=list)
    latency_ms: Mapped[int] = mapped_column(default=0)
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    cost_usd: Mapped[float | None]
    error: Mapped[str | None] = mapped_column(sa.Text)


class LeadScore(Base):
    __tablename__ = "lead_scores"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), unique=True)
    score: Mapped[int]
    label: Mapped[str] = mapped_column(sa.String(5))
    p_hot: Mapped[float]
    factors: Mapped[list] = mapped_column(sa.JSON, default=list)
    features: Mapped[dict] = mapped_column(sa.JSON, default=dict)
    model_version: Mapped[str] = mapped_column(sa.String(80), default="")


class Activity(Base):
    __tablename__ = "activities"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(sa.String(30))
    actor: Mapped[str] = mapped_column(sa.String(10), default="system")
    payload: Mapped[dict] = mapped_column(sa.JSON, default=dict)  # never put phone numbers here
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (
        sa.CheckConstraint("actor IN ('system','user','n8n')", name="ck_act_actor"),
        Index("ix_activities_lead", "lead_id", "created_at"),
    )


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(sa.String(36), unique=True)
    direction: Mapped[str] = mapped_column(sa.String(3))
    type: Mapped[str] = mapped_column(sa.String(40))
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(sa.String(10), default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[float] = mapped_column(default=0.0)  # epoch seconds
    locked_until: Mapped[float | None]
    http_status: Mapped[int | None]
    signature_ok: Mapped[bool | None]
    error: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (
        sa.CheckConstraint("direction IN ('out','in')", name="ck_we_dir"),
        sa.CheckConstraint("status IN ('pending','delivered','failed','rejected')", name="ck_we_status"),
        Index("ix_events_due", "next_attempt_at", sqlite_where=text("status = 'pending'")),
    )


class Followup(Base):
    __tablename__ = "followups"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(sa.String(10))
    due_at: Mapped[datetime] = mapped_column(UTCDateTime)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    canceled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    __table_args__ = (
        sa.CheckConstraint("kind IN ('email','call_task')", name="ck_fu_kind"),
        Index("ix_followups_due", "due_at", sqlite_where=text("sent_at IS NULL AND canceled_at IS NULL")),
    )


class CrmTask(Base):
    """Local CRM stand-in."""
    __tablename__ = "crm_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(sa.String(36))
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(sa.String(30))
    title: Mapped[str] = mapped_column(sa.String(200))
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (sa.UniqueConstraint("public_id", "kind", name="uq_crm_pid_kind"),)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(sa.String(50), primary_key=True)
    value: Mapped[dict] = mapped_column(sa.JSON)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(sa.String(20), default="analyze")
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"))
    state: Mapped[str] = mapped_column(sa.String(10), default="queued")
    run_after: Mapped[float] = mapped_column(default=0.0)
    locked_until: Mapped[float | None]
    attempts: Mapped[int] = mapped_column(default=0)
    worker: Mapped[str | None] = mapped_column(sa.String(40))
    last_error: Mapped[str | None] = mapped_column(sa.Text)
    __table_args__ = (
        sa.CheckConstraint("kind IN ('analyze')", name="ck_jobs_kind"),
        sa.CheckConstraint("state IN ('queued','running','done','failed')", name="ck_jobs_state"),
        Index("uq_jobs_active", "kind", "lead_id", unique=True, sqlite_where=text("state IN ('queued','running')")),
    )


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(sa.String(200))
    lead_public_id: Mapped[str | None] = mapped_column(sa.String(36))
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (Index("ix_notifications_user", "user_id", "read_at"),)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(sa.String(40))
    detail: Mapped[str] = mapped_column(sa.String(300), default="")  # never put phone numbers here
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------------------------------------------------------------------------
# schema creation + migration
# ---------------------------------------------------------------------------

def create_all(engine: sa.Engine) -> None:
    Base.metadata.create_all(engine)


def _alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    return cfg


def _pending_upgrade(path: str) -> bool:
    """True when an existing database with data is behind the newest migration."""
    if not path or not Path(path).exists():
        return False
    with closing(sqlite3.connect(path)) as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "leads" not in tables:
            return False
        if "alembic_version" not in tables:
            return True
        row = c.execute("SELECT version_num FROM alembic_version").fetchone()
    return row is None or row[0] != ScriptDirectory.from_config(_alembic_config()).get_current_head()


def init_db(engine: sa.Engine) -> None:
    """Create or upgrade the schema. Takes a verified backup first when an upgrade is due."""
    if _pending_upgrade(engine.url.database):
        backup_db(engine.url.database)
    create_all(engine)
    migrate_schema(engine)  # pre-Alembic databases
    cfg = _alembic_config()
    # IMMEDIATE: web and worker start together; the second one waits and then finds nothing to do
    with engine.connect().execution_options(lp_immediate=True) as conn, conn.begin():
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")


def migrate_schema(engine: sa.Engine) -> None:
    """Idempotent schema migration.

    Handles:
    1. users table: add name, active columns; rebuild to drop old CHECK constraint;
       map role='agent' -> 'user'.
    2. leads table: add owner_id column; assign existing unowned leads to first admin.
    3. chat_messages table: created by create_all().

    Uses raw DBAPI connection to avoid SQLAlchemy's auto-BEGIN event interference.
    """
    raw_conn = engine.raw_connection()
    try:
        cur = raw_conn.cursor()
        def columns(table: str) -> set[str]:
            return {r[1] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()}

        def table_names() -> set[str]:
            return {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

        cur.execute("BEGIN")

        all_tables = table_names()
        user_cols = columns("users") if "users" in all_tables else set()
        lead_cols = columns("leads") if "leads" in all_tables else set()

        # ── users: add name column ─────────────────────────────────────
        if "users" in all_tables and "name" not in user_cols:
            cur.execute("ALTER TABLE users ADD COLUMN name TEXT")
            log.info("migration: added users.name")

        # ── users: add active column ───────────────────────────────────
        if "users" in all_tables and "active" not in user_cols:
            cur.execute("ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
            log.info("migration: added users.active")

        # ── users: rebuild table to drop old CHECK constraint if needed
        if "users" in all_tables:
            create_sql = cur.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
            ).fetchone()
            create_sql = (create_sql[0] or "") if create_sql else ""
            if "'agent'" in create_sql:
                _rebuild_users_raw(cur)
            else:
                agent_count = cur.execute("SELECT COUNT(*) FROM users WHERE role='agent'").fetchone()[0]
                if agent_count:
                    cur.execute("UPDATE users SET role='user' WHERE role='agent'")
                    log.info("migration: migrated %d agent rows to role='user'", agent_count)

        # ── leads: add owner_id column ─────────────────────────────────
        if "leads" in all_tables and "owner_id" not in lead_cols:
            cur.execute("ALTER TABLE leads ADD COLUMN owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL")
            log.info("migration: added leads.owner_id")
            row = cur.execute("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1").fetchone()
            if row:
                first_admin_id = row[0]
                cur.execute("UPDATE leads SET owner_id=? WHERE owner_id IS NULL", (first_admin_id,))
                cnt = cur.execute("SELECT changes()").fetchone()[0]
                log.info("migration: assigned %d existing leads to admin id=%d", cnt, first_admin_id)

        # ── lead_embeddings ─────────────────────────────────────────────
        try:
            cur.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS lead_embeddings USING vec0(
                    lead_id INTEGER PRIMARY KEY,
                    +owner_id INTEGER,
                    +updated_at TEXT,
                    embedding float[384]
                )
            """)
            log.info("migration: lead_embeddings virtual table ensured")
        except Exception as e:
            log.warning("migration: could not ensure lead_embeddings (sqlite-vec might not be loaded): %s", e)

        cur.execute("COMMIT")
    except Exception:
        try:
            raw_conn.rollback()
        except Exception:
            pass
        raise
    finally:
        raw_conn.close()

    # Ensure new tables exist (chat_messages etc.) — idempotent DDL
    create_all(engine)


def _rebuild_users_raw(cur) -> None:
    """Rebuild users table without the old 'agent' CHECK constraint (raw sqlite3 cursor)."""
    log.info("migration: rebuilding users table to remove legacy CHECK constraint")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users_new (
            id       INTEGER PRIMARY KEY,
            email    TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role     TEXT NOT NULL DEFAULT 'user',
            name     TEXT,
            active   INTEGER NOT NULL DEFAULT 1
        )
    """)
    cur.execute("""
        INSERT OR IGNORE INTO users_new (id, email, password_hash, role, name, active)
        SELECT id, email, password_hash,
               CASE WHEN role='agent' THEN 'user' ELSE role END,
               NULL,
               COALESCE(active, 1)
        FROM users
    """)
    cur.execute("DROP TABLE users")
    cur.execute("ALTER TABLE users_new RENAME TO users")
    log.info("migration: users table rebuilt successfully")


def backup_db(database_path: str) -> Path | None:
    """Consistent, integrity-checked copy in <db folder>/backups. Includes data still in the WAL.

    Accepts a file path or a sqlite:/// URL. Never overwrites an older backup.
    """
    database_path = (database_path or "").removeprefix("sqlite:///")
    path = Path(database_path)
    if not database_path or not path.exists():
        return None
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    backup = folder / f"{path.stem}-{utcnow():%Y%m%d_%H%M%S_%f}Z.db"
    with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(backup)) as dst:
        src.backup(dst)
        result = dst.execute("PRAGMA integrity_check").fetchone()[0]
    if result != "ok":
        raise RuntimeError(f"backup {backup} failed integrity check: {result}")
    log.info("DB backup created: %s", backup)
    return backup


def mask_phone(p: str | None) -> str:
    if not p:
        return ""
    return p[:6] + "****" + p[-3:] if len(p) > 9 else "****"
