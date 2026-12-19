import sqlite3
from api import db


def test_migrations_idempotent_and_wal_enabled(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test_deftly.db")
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", db_file)
    db.reset_db_cache()

    db.init_db()
    # Second run must be a no-op without errors.
    db.init_db()

    with db.get_conn() as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        versions = conn.execute("SELECT version, name FROM schema_migrations").fetchall()
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

    assert mode.lower() == "wal"
    assert fk == 1
    assert len(versions) == len(db.MIGRATIONS)
    assert {"users", "sessions", "workspaces", "workspace_members", "managed_rooms", "audit_events"} <= tables


def test_foreign_key_cascade_enforced(tmp_path, monkeypatch):
    db_file = str(tmp_path / "fk_test.db")
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", db_file)
    db.reset_db_cache()

    with db.get_conn() as conn:
        try:
            conn.execute(
                "INSERT INTO sessions (id, token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
                ("s1", "th1", "missing-user", 9999999999.0, 1.0),
            )
            assert False, "Expected IntegrityError for missing foreign key"
        except sqlite3.IntegrityError:
            pass
