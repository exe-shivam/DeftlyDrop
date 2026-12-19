"""Transfer governance: policies, templates, quotas, managed rooms, and signed room tickets."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from api.audit import record_audit_event
from api.auth import AuthUser, require_user
from api.db import get_conn
from api.workspaces import require_workspace_role

_TICKET_SIGNING_SECRET: Optional[str] = None

router = APIRouter(prefix="/api/v1", tags=["governance"])


def configure_tickets(secret_key: str) -> None:
    global _TICKET_SIGNING_SECRET
    _TICKET_SIGNING_SECRET = secret_key


def _sign_room_ticket(claims: dict) -> str:
    if not _TICKET_SIGNING_SECRET:
        raise RuntimeError("governance.configure_tickets() was not called.")
    body = base64.urlsafe_b64encode(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).decode("ascii").rstrip("=")
    sig = hmac.new(
        _TICKET_SIGNING_SECRET.encode("utf-8"),
        body.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{body}.{sig}"


def verify_room_ticket(ticket: str, expected_room_id: str) -> Optional[dict]:
    """Verify HMAC signature, room_id binding, expiration, and active DB state."""
    if not _TICKET_SIGNING_SECRET or "." not in ticket:
        return None
    body_b64, sig_hex = ticket.split(".", 1)
    expected_sig = hmac.new(
        _TICKET_SIGNING_SECRET.encode("utf-8"),
        body_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig_hex, expected_sig):
        return None
    try:
        padded = body_b64 + "=" * (-len(body_b64) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except Exception:
        return None
    if claims.get("room_id") != expected_room_id:
        return None
    if float(claims.get("exp", 0)) < time.time():
        return None

    # Confirm room is still active and creator is still a workspace member.
    with get_conn() as conn:
        room = conn.execute(
            "SELECT status, expires_at, workspace_id, created_by FROM managed_rooms WHERE room_id = ?",
            (expected_room_id,),
        ).fetchone()
        if not room or room["status"] != "active" or room["expires_at"] < time.time():
            return None
        member = conn.execute(
            "SELECT role FROM workspace_members WHERE workspace_id = ? AND user_id = ?",
            (room["workspace_id"], room["created_by"]),
        ).fetchone()
        if not member:
            return None
    return claims


def _generate_room_id() -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    chars = "".join(secrets.choice(alphabet) for _ in range(10))
    return f"{chars[:3]}-{chars[3:7]}-{chars[7:]}"


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


def get_quota_usage(workspace_id: str, user_id: str) -> dict:
    """Compute workspace and user byte usage from transfer metadata."""
    with get_conn() as conn:
        ws = conn.execute(
            "SELECT workspace_quota_bytes, user_quota_bytes FROM workspaces WHERE id = ?",
            (workspace_id,),
        ).fetchone()
        if not ws:
            raise HTTPException(status_code=404, detail="Workspace not found.")
        ws_used = conn.execute(
            """
            SELECT COALESCE(SUM(total_bytes), 0)
            FROM transfer_metadata
            WHERE workspace_id = ? AND status IN ('started', 'completed')
            """,
            (workspace_id,),
        ).fetchone()[0]
        user_used = conn.execute(
            """
            SELECT COALESCE(SUM(total_bytes), 0)
            FROM transfer_metadata
            WHERE workspace_id = ? AND user_id = ? AND status IN ('started', 'completed')
            """,
            (workspace_id, user_id),
        ).fetchone()[0]
    return {
        "workspace_used_bytes": int(ws_used),
        "workspace_quota_bytes": int(ws["workspace_quota_bytes"]),
        "user_used_bytes": int(user_used),
        "user_quota_bytes": int(ws["user_quota_bytes"]),
    }


class CreateTemplateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    description: str = Field(default="", max_length=240)
    max_file_bytes: int = Field(..., ge=1024, le=100 * 1024**3)
    expiry_seconds: int = Field(..., ge=60, le=30 * 86400)
    require_password: bool = False
    recipient_mode: str = Field(default="anyone", pattern="^(anyone|authenticated|single_use)$")
    custom_message: str = Field(default="", max_length=400)


class CreateManagedRoomRequest(BaseModel):
    label: str = Field(default="", max_length=120)
    template_id: Optional[str] = None
    max_file_bytes: Optional[int] = Field(default=None, ge=1024, le=100 * 1024**3)
    expiry_seconds: Optional[int] = Field(default=None, ge=60, le=30 * 86400)
    max_downloads: int = Field(default=0, ge=0, le=10000)
    require_password: Optional[bool] = None
    recipient_mode: str = Field(default="anyone", pattern="^(anyone|authenticated|single_use)$")


class RecordTransferMetadataRequest(BaseModel):
    file_count: int = Field(default=1, ge=1, le=100000)
    total_bytes: int = Field(..., ge=0, le=100 * 1024**3)
    status: str = Field(..., pattern="^(started|completed|failed|cancelled)$")
    error_code: str = Field(default="", max_length=64)


@router.get("/workspaces/{workspace_id}/templates")
async def list_templates(workspace_id: str, user: AuthUser = Depends(require_user)):
    require_workspace_role(workspace_id, user, "viewer")
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM transfer_templates WHERE workspace_id = ? ORDER BY created_at DESC",
            (workspace_id,),
        ).fetchall()
    return {"templates": [dict(r) for r in rows]}


@router.post("/workspaces/{workspace_id}/templates", status_code=status.HTTP_201_CREATED)
async def create_template(
    workspace_id: str,
    payload: CreateTemplateRequest,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    require_workspace_role(workspace_id, user, "admin")
    tpl_id = f"tpl_{secrets.token_hex(12)}"
    now = time.time()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO transfer_templates
                (id, workspace_id, name, description, max_file_bytes, expiry_seconds,
                 require_password, recipient_mode, custom_message, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tpl_id,
                workspace_id,
                payload.name.strip(),
                payload.description.strip(),
                payload.max_file_bytes,
                payload.expiry_seconds,
                int(payload.require_password),
                payload.recipient_mode,
                payload.custom_message.strip(),
                user.id,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM transfer_templates WHERE id = ?", (tpl_id,)).fetchone()
    record_audit_event(
        action="governance.template_created",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="template",
        target_id=tpl_id,
        ip_address=_client_ip(request),
        details={"name": payload.name.strip()},
    )
    return {"template": dict(row)}


@router.post("/workspaces/{workspace_id}/rooms", status_code=status.HTTP_201_CREATED)
async def create_managed_room(
    workspace_id: str,
    payload: CreateManagedRoomRequest,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    require_workspace_role(workspace_id, user, "member")
    quota = get_quota_usage(workspace_id, user.id)
    if quota["workspace_used_bytes"] >= quota["workspace_quota_bytes"]:
        raise HTTPException(status_code=403, detail="Workspace transfer quota exceeded.")
    if quota["user_used_bytes"] >= quota["user_quota_bytes"]:
        raise HTTPException(status_code=403, detail="User transfer quota exceeded.")

    with get_conn() as conn:
        ws = conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        tpl = None
        if payload.template_id:
            tpl = conn.execute(
                "SELECT * FROM transfer_templates WHERE id = ? AND workspace_id = ?",
                (payload.template_id, workspace_id),
            ).fetchone()
            if not tpl:
                raise HTTPException(status_code=404, detail="Template not found.")

        max_file_bytes = min(
            payload.max_file_bytes or (tpl["max_file_bytes"] if tpl else ws["max_file_bytes"]),
            ws["max_file_bytes"],
        )
        expiry_seconds = min(
            payload.expiry_seconds or (tpl["expiry_seconds"] if tpl else ws["default_expiry_seconds"]),
            ws["default_expiry_seconds"] if ws["default_expiry_seconds"] > 0 else 30 * 86400,
        )
        require_password = bool(
            ws["require_password"]
            or (payload.require_password if payload.require_password is not None else (tpl["require_password"] if tpl else False))
        )
        recipient_mode = tpl["recipient_mode"] if tpl else payload.recipient_mode
        max_downloads = 1 if recipient_mode == "single_use" else payload.max_downloads

        room_id = _generate_room_id()
        now = time.time()
        expires_at = now + expiry_seconds
        conn.execute(
            """
            INSERT INTO managed_rooms
                (room_id, workspace_id, created_by, template_id, label, max_file_bytes,
                 max_downloads, require_password, recipient_mode, status, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                room_id,
                workspace_id,
                user.id,
                payload.template_id,
                payload.label.strip(),
                max_file_bytes,
                max_downloads,
                int(require_password),
                recipient_mode,
                expires_at,
                now,
            ),
        )
        room = conn.execute("SELECT * FROM managed_rooms WHERE room_id = ?", (room_id,)).fetchone()

    ticket = _sign_room_ticket(
        {
            "room_id": room_id,
            "workspace_id": workspace_id,
            "user_id": user.id,
            "max_file_bytes": max_file_bytes,
            "require_password": require_password,
            "recipient_mode": recipient_mode,
            "exp": expires_at,
        }
    )
    record_audit_event(
        action="room.created",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="room",
        target_id=room_id,
        ip_address=_client_ip(request),
        details={"max_file_bytes": max_file_bytes, "recipient_mode": recipient_mode},
    )
    return {"room": dict(room), "ticket": ticket}


@router.get("/workspaces/{workspace_id}/rooms")
async def list_managed_rooms(workspace_id: str, user: AuthUser = Depends(require_user)):
    require_workspace_role(workspace_id, user, "viewer")
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM managed_rooms WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 100",
            (workspace_id,),
        ).fetchall()
    return {"rooms": [dict(r) for r in rows]}


@router.post("/workspaces/{workspace_id}/rooms/{room_id}/revoke")
async def revoke_managed_room(
    workspace_id: str,
    room_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    require_workspace_role(workspace_id, user, "admin")
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE managed_rooms SET status = 'revoked' WHERE room_id = ? AND workspace_id = ?",
            (room_id, workspace_id),
        )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Room not found.")
    record_audit_event(
        action="room.revoked",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="room",
        target_id=room_id,
        ip_address=_client_ip(request),
    )
    return {"status": "revoked"}


@router.post("/workspaces/{workspace_id}/rooms/{room_id}/transfers", status_code=status.HTTP_201_CREATED)
async def record_transfer_metadata(
    workspace_id: str,
    room_id: str,
    payload: RecordTransferMetadataRequest,
    user: AuthUser = Depends(require_user),
):
    """Record transfer metadata (counts & bytes only; never file names or keys) and enforce policies."""
    require_workspace_role(workspace_id, user, "member")
    with get_conn() as conn:
        room = conn.execute(
            "SELECT * FROM managed_rooms WHERE room_id = ? AND workspace_id = ?",
            (room_id, workspace_id),
        ).fetchone()
        if not room:
            raise HTTPException(status_code=404, detail="Managed room not found.")
        if room["status"] != "active" or room["expires_at"] < time.time():
            raise HTTPException(status_code=403, detail="Managed room has expired or been revoked.")
        if payload.total_bytes > room["max_file_bytes"]:
            raise HTTPException(status_code=413, detail="Transfer exceeds workspace/room max_file_bytes policy.")
        if room["max_downloads"] > 0 and room["download_count"] >= room["max_downloads"]:
            raise HTTPException(status_code=403, detail="Room download limit reached.")

        quota = get_quota_usage(workspace_id, user.id)
        if quota["workspace_used_bytes"] + payload.total_bytes > quota["workspace_quota_bytes"]:
            raise HTTPException(status_code=403, detail="Workspace quota would be exceeded.")
        if quota["user_used_bytes"] + payload.total_bytes > quota["user_quota_bytes"]:
            raise HTTPException(status_code=403, detail="User quota would be exceeded.")

        transfer_id = f"trf_{secrets.token_hex(12)}"
        now = time.time()
        completed_at = now if payload.status in ("completed", "failed", "cancelled") else None
        conn.execute(
            """
            INSERT INTO transfer_metadata
                (id, room_id, workspace_id, user_id, file_count, total_bytes, status, error_code, created_at, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                transfer_id,
                room_id,
                workspace_id,
                user.id,
                payload.file_count,
                payload.total_bytes,
                payload.status,
                payload.error_code,
                now,
                completed_at,
            ),
        )
        if payload.status == "completed":
            conn.execute(
                "UPDATE managed_rooms SET download_count = download_count + 1 WHERE room_id = ?",
                (room_id,),
            )

    return {"transfer_id": transfer_id, "status": payload.status}


class QuotaCheckRequest(BaseModel):
    bytes_requested: int = Field(..., ge=0, le=100 * 1024**3)


@router.get("/workspaces/{workspace_id}/quota")
async def get_workspace_quota(workspace_id: str, user: AuthUser = Depends(require_user)):
    """Return current workspace and caller quota usage."""
    require_workspace_role(workspace_id, user, "viewer")
    return {"quota": get_quota_usage(workspace_id, user.id)}


@router.post("/workspaces/{workspace_id}/quota/check")
async def check_quota_preflight(
    workspace_id: str,
    payload: QuotaCheckRequest,
    user: AuthUser = Depends(require_user),
):
    """Preflight check whether a transfer of `bytes_requested` fits within policy and quotas."""
    require_workspace_role(workspace_id, user, "member")
    with get_conn() as conn:
        ws = conn.execute(
            "SELECT max_file_bytes FROM workspaces WHERE id = ?",
            (workspace_id,),
        ).fetchone()
    quota = get_quota_usage(workspace_id, user.id)
    reasons: list[str] = []
    if payload.bytes_requested > ws["max_file_bytes"]:
        reasons.append("exceeds_max_file_bytes")
    if quota["workspace_used_bytes"] + payload.bytes_requested > quota["workspace_quota_bytes"]:
        reasons.append("exceeds_workspace_quota")
    if quota["user_used_bytes"] + payload.bytes_requested > quota["user_quota_bytes"]:
        reasons.append("exceeds_user_quota")
    return {"allowed": len(reasons) == 0, "reasons": reasons, "quota": quota}


@router.post("/workspaces/{workspace_id}/rooms/expire-stale")
async def expire_stale_rooms(
    workspace_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    """Transition all active rooms past their expiry timestamp to 'expired'."""
    require_workspace_role(workspace_id, user, "admin")
    now = time.time()
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE managed_rooms SET status = 'expired' WHERE workspace_id = ? AND status = 'active' AND expires_at < ?",
            (workspace_id, now),
        )
        expired_count = cur.rowcount
    if expired_count:
        record_audit_event(
            action="room.stale_expired",
            workspace_id=workspace_id,
            actor_id=user.id,
            target_type="workspace",
            target_id=workspace_id,
            ip_address=_client_ip(request),
            details={"expired_count": expired_count},
        )
    return {"expired_count": expired_count}


@router.delete("/workspaces/{workspace_id}/templates/{template_id}")
async def delete_template(
    workspace_id: str,
    template_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    require_workspace_role(workspace_id, user, "admin")
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM transfer_templates WHERE id = ? AND workspace_id = ?",
            (template_id, workspace_id),
        )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Template not found.")
    record_audit_event(
        action="governance.template_deleted",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="template",
        target_id=template_id,
        ip_address=_client_ip(request),
    )
    return {"status": "deleted"}


@router.get("/rooms/{room_id}/share-info")
async def get_public_share_info(room_id: str):
    """Public share-page metadata for a managed room (no auth required, zero secrets exposed)."""
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT r.room_id, r.label, r.max_file_bytes, r.require_password,
                   r.recipient_mode, r.status, r.expires_at,
                   w.name AS workspace_name, w.share_title, w.share_message, w.accent_color
            FROM managed_rooms r
            JOIN workspaces w ON w.id = r.workspace_id
            WHERE r.room_id = ?
            """,
            (room_id,),
        ).fetchone()
    if not row:
        return {"managed": False}
    is_expired = row["status"] != "active" or row["expires_at"] < time.time()
    return {
        "managed": True,
        "room_id": row["room_id"],
        "label": row["label"],
        "workspace_name": row["workspace_name"],
        "share_title": row["share_title"],
        "share_message": row["share_message"],
        "accent_color": row["accent_color"],
        "max_file_bytes": row["max_file_bytes"],
        "require_password": bool(row["require_password"]),
        "recipient_mode": row["recipient_mode"],
        "active": not is_expired,
        "expires_at": row["expires_at"],
    }
