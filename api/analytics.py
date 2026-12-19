"""Operational intelligence: aggregate workspace analytics and connection diagnostics."""

from __future__ import annotations

import time
from fastapi import APIRouter, Depends

from api.auth import AuthUser, require_user
from api.db import get_conn
from api.governance import get_quota_usage
from api.signaling import registry_stats
from api.workspaces import require_workspace_role

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/analytics", tags=["analytics"])


@router.get("")
async def get_workspace_analytics(workspace_id: str, user: AuthUser = Depends(require_user)):
    """Return aggregate transfer metadata analytics (no plaintext filenames or keys)."""
    require_workspace_role(workspace_id, user, "viewer")
    now = time.time()
    quota = get_quota_usage(workspace_id, user.id)

    with get_conn() as conn:
        totals = conn.execute(
            """
            SELECT
                COUNT(*) AS total_transfers,
                COALESCE(SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_transfers,
                COALESCE(SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_transfers,
                COALESCE(SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled_transfers,
                COALESCE(SUM(file_count), 0) AS total_files,
                COALESCE(SUM(total_bytes), 0) AS total_bytes
            FROM transfer_metadata
            WHERE workspace_id = ?
            """,
            (workspace_id,),
        ).fetchone()
        active_rooms = conn.execute(
            """
            SELECT COUNT(*) FROM managed_rooms
            WHERE workspace_id = ? AND status = 'active' AND expires_at > ?
            """,
            (workspace_id, now),
        ).fetchone()[0]
        recent = conn.execute(
            """
            SELECT id, room_id, file_count, total_bytes, status, error_code, created_at, completed_at
            FROM transfer_metadata
            WHERE workspace_id = ?
            ORDER BY created_at DESC
            LIMIT 25
            """,
            (workspace_id,),
        ).fetchall()
        error_breakdown = conn.execute(
            """
            SELECT error_code, COUNT(*) AS count
            FROM transfer_metadata
            WHERE workspace_id = ? AND status = 'failed' AND error_code != ''
            GROUP BY error_code
            ORDER BY count DESC
            LIMIT 10
            """,
            (workspace_id,),
        ).fetchall()

    return {
        "quota": quota,
        "summary": {
            "total_transfers": int(totals["total_transfers"]),
            "completed_transfers": int(totals["completed_transfers"]),
            "failed_transfers": int(totals["failed_transfers"]),
            "cancelled_transfers": int(totals["cancelled_transfers"]),
            "total_files": int(totals["total_files"]),
            "total_bytes": int(totals["total_bytes"]),
            "active_rooms": int(active_rooms),
        },
        "error_breakdown": [dict(r) for r in error_breakdown],
        "recent_transfers": [dict(r) for r in recent],
        "signaling": registry_stats(),
    }
