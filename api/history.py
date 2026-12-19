"""Paginated transfer history, filtering, and formula-safe CSV/JSON export."""

from __future__ import annotations

import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from api.auth import AuthUser, require_user
from api.db import get_conn
from api.validation import neutralize_csv_cell
from api.workspaces import require_workspace_role

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/transfers", tags=["history"])


@router.get("")
async def list_transfer_history(
    workspace_id: str,
    status: Optional[str] = Query(default=None, pattern="^(started|completed|failed|cancelled)$"),
    room_id: Optional[str] = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    export_format: str = Query(default="json", alias="format", pattern="^(json|csv)$"),
    user: AuthUser = Depends(require_user),
):
    """List workspace transfer metadata history with optional filtering and CSV export."""
    require_workspace_role(workspace_id, user, "viewer")

    clauses = ["workspace_id = ?"]
    params: list[object] = [workspace_id]
    if status:
        clauses.append("status = ?")
        params.append(status)
    if room_id:
        clauses.append("room_id = ?")
        params.append(room_id)
    where_sql = " AND ".join(clauses)

    with get_conn() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM transfer_metadata WHERE {where_sql}",
            params,
        ).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT id, room_id, user_id, file_count, total_bytes, status, error_code, created_at, completed_at
            FROM transfer_metadata
            WHERE {where_sql}
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()

    items = [dict(r) for r in rows]
    if export_format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "room_id", "user_id", "file_count", "total_bytes", "status", "error_code", "created_at", "completed_at"])
        for row in items:
            writer.writerow(
                [
                    neutralize_csv_cell(row[col])
                    for col in ("id", "room_id", "user_id", "file_count", "total_bytes", "status", "error_code", "created_at", "completed_at")
                ]
            )
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="deftlydrop-{workspace_id}-history.csv"'},
        )

    return {
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "transfers": items,
    }
