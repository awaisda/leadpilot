import os
import sqlite3
import pytest
from pathlib import Path
from leadpilot.db import migrate_schema
from sqlalchemy import create_engine

def test_migrate_schema_idempotent_and_correct(tmp_path):
    db_path = tmp_path / "test_legacy.db"
    
    # 1. Create legacy DB structure
    c = sqlite3.connect(str(db_path))
    c.execute('''
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'agent'))
        )
    ''')
    c.execute("INSERT INTO users(email, password_hash, role) VALUES ('admin1@x.com', 'h', 'admin')")
    c.execute("INSERT INTO users(email, password_hash, role) VALUES ('agent1@x.com', 'h', 'agent')")
    
    c.execute('''
        CREATE TABLE leads (
            id INTEGER PRIMARY KEY,
            email TEXT,
            created_at TEXT NOT NULL
        )
    ''')
    c.execute("INSERT INTO leads(email, created_at) VALUES ('l1@x.com', '2023-01-01')")
    c.execute("INSERT INTO leads(email, created_at) VALUES ('l2@x.com', '2023-01-01')")
    c.commit()
    c.close()

    engine = create_engine(f"sqlite:///{db_path}")

    # 2. Run migration TWICE (idempotency)
    migrate_schema(engine)
    migrate_schema(engine)

    # 3. Assertions
    c = sqlite3.connect(str(db_path))
    
    # Agents became 'user'
    users = c.execute('SELECT email, role FROM users ORDER BY email').fetchall()
    assert users == [('admin1@x.com', 'admin'), ('agent1@x.com', 'user')]
    
    # All old leads assigned to the first admin (admin1)
    admin_id = c.execute("SELECT id FROM users WHERE email='admin1@x.com'").fetchone()[0]
    leads = c.execute('SELECT email, owner_id FROM leads ORDER BY email').fetchall()
    assert leads == [('l1@x.com', admin_id), ('l2@x.com', admin_id)]
    
    c.close()
    
    # Backup file was created
    backup_path = db_path.with_suffix(".bak")
    assert backup_path.exists()
