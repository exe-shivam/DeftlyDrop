"""SQLite persistence and versioned schema migrations for DeftlyDrop Mode B.

Mode A (private ephemeral P2P rooms) never touches this database. Mode B (optional
managed workspaces, policies, quotas, metadata history, and audit logs) uses SQLite
with WAL mode and foreign keys enabled.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Iterator, Optional

_DB_LOCK = threading.RLock()
_INITIALIZED_PATHS: set[str] = set()

MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "initial_workspace_governance",
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            token_hash TEXT NOT NULL UNIQUE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at REAL NOT NULL,
            created_at REAL NOT NULL,
            ip_address TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);

        CREATE TABLE IF NOT EXISTS workspaces (
            id TEXT PRIMARY KEY,
            slug TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            share_title TEXT NOT NULL DEFAULT '',
            share_message TEXT NOT NULL DEFAULT '',
            accent_color TEXT NOT NULL DEFAULT '#2563eb',
            max_file_bytes INTEGER NOT NULL DEFAULT 2147483648,
            default_expiry_seconds INTEGER NOT NULL DEFAULT 86400,
            workspace_quota_bytes INTEGER NOT NULL DEFAULT 53687091200,
            user_quota_bytes INTEGER NOT NULL DEFAULT 10737418240,
            allow_open_mode INTEGER NOT NULL DEFAULT 0,
            require_password INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workspace_members (
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'member', 'viewer')),
            joined_at REAL NOT NULL,
            PRIMARY KEY (workspace_id, user_id)
        );
        CREATE INDEX IF NOT EXISTS idx_ws_members_user ON workspace_members(user_id);

        CREATE TABLE IF NOT EXISTS workspace_invitations (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'member', 'viewer')),
            token_hash TEXT NOT NULL UNIQUE,
            invited_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at REAL NOT NULL,
            accepted_at REAL,
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ws_invites_ws ON workspace_invitations(workspace_id);

        CREATE TABLE IF NOT EXISTS api_tokens (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL CHECK (role IN ('admin', 'member', 'viewer')),
            expires_at REAL,
            last_used_at REAL,
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_api_tokens_ws ON api_tokens(workspace_id);

        CREATE TABLE IF NOT EXISTS transfer_templates (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            max_file_bytes INTEGER NOT NULL,
            expiry_seconds INTEGER NOT NULL,
            require_password INTEGER NOT NULL DEFAULT 0,
            recipient_mode TEXT NOT NULL DEFAULT 'anyone' CHECK (recipient_mode IN ('anyone', 'authenticated', 'single_use')),
            custom_message TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_templates_ws ON transfer_templates(workspace_id);

        CREATE TABLE IF NOT EXISTS managed_rooms (
            room_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            created_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            template_id TEXT REFERENCES transfer_templates(id) ON DELETE SET NULL,
            label TEXT NOT NULL DEFAULT '',
            max_file_bytes INTEGER NOT NULL,
            max_downloads INTEGER NOT NULL DEFAULT 0,
            download_count INTEGER NOT NULL DEFAULT 0,
            require_password INTEGER NOT NULL DEFAULT 0,
            recipient_mode TEXT NOT NULL DEFAULT 'anyone' CHECK (recipient_mode IN ('anyone', 'authenticated', 'single_use')),
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired', 'revoked')),
            expires_at REAL NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_managed_rooms_ws ON managed_rooms(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_managed_rooms_expires ON managed_rooms(expires_at);

        CREATE TABLE IF NOT EXISTS transfer_metadata (
            id TEXT PRIMARY KEY,
            room_id TEXT NOT NULL REFERENCES managed_rooms(room_id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            file_count INTEGER NOT NULL DEFAULT 1,
            total_bytes INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL CHECK (status IN ('started', 'completed', 'failed', 'cancelled')),
            error_code TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL,
            completed_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_transfer_meta_ws ON transfer_metadata(workspace_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_transfer_meta_user ON transfer_metadata(user_id, created_at);

        CREATE TABLE IF NOT EXISTS webhook_subscriptions (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            url TEXT NOT NULL,
            events_json TEXT NOT NULL,
            signing_secret TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_webhooks_ws ON webhook_subscriptions(workspace_id);

        CREATE TABLE IF NOT EXISTS webhook_deliveries (
            id TEXT PRIMARY KEY,
            webhook_id TEXT NOT NULL REFERENCES webhook_subscriptions(id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            status_code INTEGER NOT NULL DEFAULT 0,
            success INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '',
            delivered_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_webhook_deliv_wh ON webhook_deliveries(webhook_id, delivered_at);

        CREATE TABLE IF NOT EXISTS audit_events (
            id TEXT PRIMARY KEY,
            workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
            actor_id TEXT REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL DEFAULT '',
            target_id TEXT NOT NULL DEFAULT '',
            ip_address TEXT NOT NULL DEFAULT '',
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_audit_ws_time ON audit_events(workspace_id, created_at);
        """,
    ),
]


def get_db_path() -> str:
    return os.getenv("DEFTLYDROP_DB_PATH", "./data/deftlydrop.db")


def _connect(path: str) -> sqlite3.Connection:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def init_db(db_path: Optional[str] = None) -> str:
    """Initialize SQLite schema and apply any pending migrations idempotently."""
    path = db_path or get_db_path()
    with _DB_LOCK:
        conn = _connect(path)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at REAL NOT NULL
                )
                """
            )
            applied = {
                row["version"]
                for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
            }
            for version, name, sql in MIGRATIONS:
                if version in applied:
                    continue
                with conn:
                    conn.executescript(sql)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                        (version, name, time.time()),
                    )
            _INITIALIZED_PATHS.add(path)
        finally:
            conn.close()
    return path


def reset_db_cache() -> None:
    """Clear initialized path cache (used by tests when switching DB paths)."""
    with _DB_LOCK:
        _INITIALIZED_PATHS.clear()


@contextmanager
def get_conn(db_path: Optional[str] = None) -> Iterator[sqlite3.Connection]:
    """Yield a transaction-managed SQLite connection."""
    path = db_path or get_db_path()
    if path not in _INITIALIZED_PATHS:
        init_db(path)
    conn = _connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
