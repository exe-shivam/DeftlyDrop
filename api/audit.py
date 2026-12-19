"""Administrator audit logging with automatic secret redaction."""

from __future__ import annotations

import json
import secrets
import time
from typing import Any, Optional

from api.db import get_conn

_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "secret",
        "signing_secret",
        "token",
        "token_hash",
        "api_key",
        "authorization",
        "cookie",
        "room_key",
    }
)


def redact_details(details: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Strip or mask any sensitive keys before persisting audit metadata."""
    if not details:
        return {}
    clean: dict[str, Any] = {}
    for k, v in details.items():
        if k.lower() in _SENSITIVE_KEYS:
            clean[k] = "[REDACTED]"
        elif isinstance(v, dict):
            clean[k] = redact_details(v)
        else:
            clean[k] = v
    return clean


def record_audit_event(
    *,
    action: str,
    workspace_id: Optional[str] = None,
    actor_id: Optional[str] = None,
    target_type: str = "",
    target_id: str = "",
    ip_address: str = "",
    details: Optional[dict[str, Any]] = None,
) -> str:
    """Append an immutable audit event to SQLite."""
    event_id = f"aud_{secrets.token_hex(12)}"
    safe_details = json.dumps(redact_details(details), separators=(",", ":"))
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO audit_events
                (id, workspace_id, actor_id, action, target_type, target_id, ip_address, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                workspace_id,
                actor_id,
                action,
                target_type,
                target_id,
                ip_address[:64],
                safe_details,
                time.time(),
            ),
        )
    return event_id


def list_audit_events(
    workspace_id: str,
    *,
    limit: int = 50,
    offset: int = 0,
    action_prefix: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Return recent audit events for a workspace, newest first."""
    capped = max(1, min(limit, 200))
    off = max(0, offset)
    with get_conn() as conn:
        if action_prefix:
            rows = conn.execute(
                """
                SELECT a.*, u.email AS actor_email, u.display_name AS actor_name
                FROM audit_events a
                LEFT JOIN users u ON u.id = a.actor_id
                WHERE a.workspace_id = ? AND a.action LIKE ?
                ORDER BY a.created_at DESC
                LIMIT ? OFFSET ?
                """,
                (workspace_id, f"{action_prefix}%", capped, off),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT a.*, u.email AS actor_email, u.display_name AS actor_name
                FROM audit_events a
                LEFT JOIN users u ON u.id = a.actor_id
                WHERE a.workspace_id = ?
                ORDER BY a.created_at DESC
                LIMIT ? OFFSET ?
                """,
                (workspace_id, capped, off),
            ).fetchall()
    return [
        {
            "id": r["id"],
            "workspace_id": r["workspace_id"],
            "actor_id": r["actor_id"],
            "actor_email": r["actor_email"],
            "actor_name": r["actor_name"],
            "action": r["action"],
            "target_type": r["target_type"],
            "target_id": r["target_id"],
            "ip_address": r["ip_address"],
            "details": json.loads(r["details_json"] or "{}"),
            "created_at": r["created_at"],
        }
        for r in rows
    ]
