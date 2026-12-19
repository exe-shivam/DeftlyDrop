"""Workspaces, RBAC, member invitations, and workspace-scoped API tokens."""

from __future__ import annotations

import re
import secrets
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from api.audit import list_audit_events, record_audit_event
from api.auth import AuthUser, hash_token, require_user
from api.db import get_conn

ROLE_RANK = {"viewer": 1, "member": 2, "admin": 3, "owner": 4}
_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$")
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_INVITE_TTL_SECONDS = 7 * 86400

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


def require_workspace_role(
    workspace_id: str,
    user: AuthUser,
    min_role: str = "viewer",
) -> str:
    """Enforce workspace membership and minimum RBAC role server-side."""
    if user.api_token_workspace_id is not None:
        if user.api_token_workspace_id != workspace_id:
            raise HTTPException(status_code=403, detail="API token is not valid for this workspace.")
        token_role = user.api_token_role or "viewer"
        if ROLE_RANK.get(token_role, 0) < ROLE_RANK[min_role]:
            raise HTTPException(status_code=403, detail="API token role lacks permission.")

    with get_conn() as conn:
        row = conn.execute(
            "SELECT role FROM workspace_members WHERE workspace_id = ? AND user_id = ?",
            (workspace_id, user.id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="Not a member of this workspace.")
    role = row["role"]
    if ROLE_RANK.get(role, 0) < ROLE_RANK[min_role]:
        raise HTTPException(status_code=403, detail=f"Requires {min_role} role or higher.")
    return role


def _serialize_workspace(row, role: str) -> dict:
    return {
        "id": row["id"],
        "slug": row["slug"],
        "name": row["name"],
        "owner_id": row["owner_id"],
        "role": role,
        "share_title": row["share_title"],
        "share_message": row["share_message"],
        "accent_color": row["accent_color"],
        "max_file_bytes": row["max_file_bytes"],
        "default_expiry_seconds": row["default_expiry_seconds"],
        "workspace_quota_bytes": row["workspace_quota_bytes"],
        "user_quota_bytes": row["user_quota_bytes"],
        "allow_open_mode": bool(row["allow_open_mode"]),
        "require_password": bool(row["require_password"]),
        "created_at": row["created_at"],
    }


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    slug: str = Field(..., min_length=3, max_length=48)


class UpdateWorkspaceSettingsRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    share_title: Optional[str] = Field(default=None, max_length=120)
    share_message: Optional[str] = Field(default=None, max_length=500)
    accent_color: Optional[str] = Field(default=None, max_length=7)
    max_file_bytes: Optional[int] = Field(default=None, ge=1024, le=100 * 1024**3)
    default_expiry_seconds: Optional[int] = Field(default=None, ge=60, le=30 * 86400)
    workspace_quota_bytes: Optional[int] = Field(default=None, ge=1024 * 1024, le=10 * 1024**4)
    user_quota_bytes: Optional[int] = Field(default=None, ge=1024 * 1024, le=1024**4)
    allow_open_mode: Optional[bool] = None
    require_password: Optional[bool] = None


class CreateInviteRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    role: str = Field(default="member", pattern="^(admin|member|viewer)$")


class AcceptInviteRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=128)


class CreateApiTokenRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=64)
    role: str = Field(default="member", pattern="^(admin|member|viewer)$")
    expires_in_days: Optional[int] = Field(default=90, ge=1, le=365)


@router.get("")
async def list_workspaces(user: AuthUser = Depends(require_user)):
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT w.*, m.role
            FROM workspaces w
            JOIN workspace_members m ON m.workspace_id = w.id
            WHERE m.user_id = ?
            ORDER BY w.created_at DESC
            """,
            (user.id,),
        ).fetchall()
    return {"workspaces": [_serialize_workspace(r, r["role"]) for r in rows]}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: CreateWorkspaceRequest,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    slug = payload.slug.strip().lower()
    if not _SLUG_RE.fullmatch(slug):
        raise HTTPException(
            status_code=400,
            detail="Slug must be 3-48 lowercase alphanumeric characters or hyphens.",
        )
    ws_id = f"ws_{secrets.token_hex(12)}"
    now = time.time()
    name = payload.name.strip()

    with get_conn() as conn:
        if conn.execute("SELECT id FROM workspaces WHERE slug = ?", (slug,)).fetchone():
            raise HTTPException(status_code=409, detail="Workspace slug already exists.")
        conn.execute(
            """
            INSERT INTO workspaces (id, slug, name, owner_id, share_title, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (ws_id, slug, name, user.id, f"{name} · Secure Drop", now),
        )
        conn.execute(
            """
            INSERT INTO workspace_members (workspace_id, user_id, role, joined_at)
            VALUES (?, ?, 'owner', ?)
            """,
            (ws_id, user.id, now),
        )
        row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone()

    record_audit_event(
        action="workspace.created",
        workspace_id=ws_id,
        actor_id=user.id,
        target_type="workspace",
        target_id=ws_id,
        ip_address=_client_ip(request),
        details={"slug": slug, "name": name},
    )
    return {"workspace": _serialize_workspace(row, "owner")}


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: str, user: AuthUser = Depends(require_user)):
    role = require_workspace_role(workspace_id, user, "viewer")
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    return {"workspace": _serialize_workspace(row, role)}


@router.patch("/{workspace_id}")
async def update_workspace(
    workspace_id: str,
    payload: UpdateWorkspaceSettingsRequest,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    role = require_workspace_role(workspace_id, user, "admin")
    updates: dict[str, object] = {}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.share_title is not None:
        updates["share_title"] = payload.share_title.strip()
    if payload.share_message is not None:
        updates["share_message"] = payload.share_message.strip()
    if payload.accent_color is not None:
        if not _COLOR_RE.fullmatch(payload.accent_color):
            raise HTTPException(status_code=400, detail="accent_color must be #RRGGBB.")
        updates["accent_color"] = payload.accent_color
    if payload.max_file_bytes is not None:
        updates["max_file_bytes"] = payload.max_file_bytes
    if payload.default_expiry_seconds is not None:
        updates["default_expiry_seconds"] = payload.default_expiry_seconds
    if payload.workspace_quota_bytes is not None:
        updates["workspace_quota_bytes"] = payload.workspace_quota_bytes
    if payload.user_quota_bytes is not None:
        updates["user_quota_bytes"] = payload.user_quota_bytes
    if payload.allow_open_mode is not None:
        updates["allow_open_mode"] = int(payload.allow_open_mode)
    if payload.require_password is not None:
        updates["require_password"] = int(payload.require_password)

    if updates:
        cols = ", ".join(f"{k} = ?" for k in updates)
        vals = list(updates.values()) + [workspace_id]
        with get_conn() as conn:
            conn.execute(f"UPDATE workspaces SET {cols} WHERE id = ?", vals)
        record_audit_event(
            action="workspace.settings_updated",
            workspace_id=workspace_id,
            actor_id=user.id,
            target_type="workspace",
            target_id=workspace_id,
            ip_address=_client_ip(request),
            details={"fields": sorted(updates.keys())},
        )

    with get_conn() as conn:
        row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
    return {"workspace": _serialize_workspace(row, role)}


@router.get("/{workspace_id}/members")
async def list_members(workspace_id: str, user: AuthUser = Depends(require_user)):
    require_workspace_role(workspace_id, user, "viewer")
    with get_conn() as conn:
        members = conn.execute(
            """
            SELECT u.id, u.email, u.display_name, m.role, m.joined_at
            FROM workspace_members m
            JOIN users u ON u.id = m.user_id
            WHERE m.workspace_id = ?
            ORDER BY m.joined_at ASC
            """,
            (workspace_id,),
        ).fetchall()
        invites = conn.execute(
            """
            SELECT id, email, role, expires_at, accepted_at, created_at
            FROM workspace_invitations
            WHERE workspace_id = ? AND accepted_at IS NULL AND expires_at > ?
            ORDER BY created_at DESC
            """,
            (workspace_id, time.time()),
        ).fetchall()
    return {
        "members": [dict(m) for m in members],
        "invitations": [dict(i) for i in invites],
    }


@router.post("/{workspace_id}/invitations", status_code=status.HTTP_201_CREATED)
async def create_invitation(
    workspace_id: str,
    payload: CreateInviteRequest,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    require_workspace_role(workspace_id, user, "admin")
    email = payload.email.strip().lower()
    raw_token = secrets.token_urlsafe(24)
    invite_id = f"inv_{secrets.token_hex(12)}"
    now = time.time()

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO workspace_invitations
                (id, workspace_id, email, role, token_hash, invited_by, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                invite_id,
                workspace_id,
                email,
                payload.role,
                hash_token(raw_token),
                user.id,
                now + _INVITE_TTL_SECONDS,
                now,
            ),
        )

    record_audit_event(
        action="workspace.member_invited",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="invitation",
        target_id=invite_id,
        ip_address=_client_ip(request),
        details={"email": email, "role": payload.role},
    )
    return {
        "invitation": {
            "id": invite_id,
            "workspace_id": workspace_id,
            "email": email,
            "role": payload.role,
            "expires_at": now + _INVITE_TTL_SECONDS,
            "invite_token": raw_token,
        }
    }


@router.post("/invitations/accept")
async def accept_invitation(
    payload: AcceptInviteRequest,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    th = hash_token(payload.token)
    now = time.time()
    with get_conn() as conn:
        inv = conn.execute(
            "SELECT * FROM workspace_invitations WHERE token_hash = ?",
            (th,),
        ).fetchone()
        if not inv or inv["accepted_at"] is not None or inv["expires_at"] < now:
            raise HTTPException(status_code=400, detail="Invitation is invalid or expired.")
        if inv["email"].lower() != user.email.lower():
            raise HTTPException(status_code=403, detail="Invitation email does not match your account.")
        conn.execute(
            """
            INSERT INTO workspace_members (workspace_id, user_id, role, joined_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(workspace_id, user_id) DO UPDATE SET role = excluded.role
            """,
            (inv["workspace_id"], user.id, inv["role"], now),
        )
        conn.execute(
            "UPDATE workspace_invitations SET accepted_at = ? WHERE id = ?",
            (now, inv["id"]),
        )

    record_audit_event(
        action="workspace.member_joined",
        workspace_id=inv["workspace_id"],
        actor_id=user.id,
        target_type="user",
        target_id=user.id,
        ip_address=_client_ip(request),
        details={"role": inv["role"]},
    )
    return {"workspace_id": inv["workspace_id"], "role": inv["role"]}


class UpdateMemberRoleRequest(BaseModel):
    role: str = Field(..., pattern="^(admin|member|viewer)$")


@router.patch("/{workspace_id}/members/{member_user_id}/role")
async def update_member_role(
    workspace_id: str,
    member_user_id: str,
    payload: UpdateMemberRoleRequest,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    """Promote or demote a workspace member while preventing privilege escalation."""
    actor_role = require_workspace_role(workspace_id, user, "admin")
    if ROLE_RANK[payload.role] >= ROLE_RANK[actor_role] and actor_role != "owner":
        raise HTTPException(
            status_code=403,
            detail="Only workspace owners may assign the admin role.",
        )
    with get_conn() as conn:
        target = conn.execute(
            "SELECT role FROM workspace_members WHERE workspace_id = ? AND user_id = ?",
            (workspace_id, member_user_id),
        ).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Member not found.")
        if target["role"] == "owner":
            raise HTTPException(status_code=400, detail="Workspace owner role cannot be modified.")
        if target["role"] == "admin" and actor_role != "owner":
            raise HTTPException(status_code=403, detail="Only workspace owner can modify an admin's role.")
        conn.execute(
            "UPDATE workspace_members SET role = ? WHERE workspace_id = ? AND user_id = ?",
            (payload.role, workspace_id, member_user_id),
        )
        # Clamp any existing API tokens belonging to the user so demotion takes effect immediately.
        conn.execute(
            "UPDATE api_tokens SET role = ? WHERE workspace_id = ? AND user_id = ? AND "
            "CASE role WHEN 'admin' THEN 3 WHEN 'member' THEN 2 ELSE 1 END > ?",
            (payload.role, workspace_id, member_user_id, ROLE_RANK[payload.role]),
        )

    record_audit_event(
        action="workspace.member_role_updated",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="user",
        target_id=member_user_id,
        ip_address=_client_ip(request),
        details={"previous_role": target["role"], "new_role": payload.role},
    )
    return {"user_id": member_user_id, "role": payload.role}


@router.delete("/{workspace_id}/members/{member_user_id}")
async def remove_member(
    workspace_id: str,
    member_user_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    actor_role = require_workspace_role(workspace_id, user, "admin")
    with get_conn() as conn:
        target = conn.execute(
            "SELECT role FROM workspace_members WHERE workspace_id = ? AND user_id = ?",
            (workspace_id, member_user_id),
        ).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Member not found.")
        if target["role"] == "owner":
            raise HTTPException(status_code=400, detail="Workspace owner cannot be removed.")
        if target["role"] == "admin" and actor_role != "owner":
            raise HTTPException(status_code=403, detail="Only workspace owner can remove an admin.")
        conn.execute(
            "DELETE FROM workspace_members WHERE workspace_id = ? AND user_id = ?",
            (workspace_id, member_user_id),
        )
        # Revoke any API tokens scoped to this user+workspace immediately.
        conn.execute(
            "DELETE FROM api_tokens WHERE workspace_id = ? AND user_id = ?",
            (workspace_id, member_user_id),
        )

    record_audit_event(
        action="workspace.member_removed",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="user",
        target_id=member_user_id,
        ip_address=_client_ip(request),
    )
    return {"status": "removed"}


@router.post("/{workspace_id}/tokens", status_code=status.HTTP_201_CREATED)
async def create_api_token(
    workspace_id: str,
    payload: CreateApiTokenRequest,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    caller_role = require_workspace_role(workspace_id, user, "member")
    if ROLE_RANK[payload.role] > ROLE_RANK[caller_role]:
        raise HTTPException(status_code=403, detail="Cannot mint an API token with higher role than your own.")

    raw_token = f"dd_tok_{secrets.token_urlsafe(32)}"
    token_id = f"tok_{secrets.token_hex(12)}"
    now = time.time()
    expires_at = now + payload.expires_in_days * 86400 if payload.expires_in_days else None

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO api_tokens (id, user_id, workspace_id, name, token_hash, role, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                token_id,
                user.id,
                workspace_id,
                payload.name.strip(),
                hash_token(raw_token),
                payload.role,
                expires_at,
                now,
            ),
        )

    record_audit_event(
        action="workspace.api_token_created",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="api_token",
        target_id=token_id,
        ip_address=_client_ip(request),
        details={"role": payload.role, "name": payload.name.strip()},
    )
    return {
        "token": {
            "id": token_id,
            "name": payload.name.strip(),
            "role": payload.role,
            "expires_at": expires_at,
            "secret": raw_token,
        }
    }


@router.get("/{workspace_id}/tokens")
async def list_api_tokens(workspace_id: str, user: AuthUser = Depends(require_user)):
    require_workspace_role(workspace_id, user, "admin")
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, user_id, name, role, expires_at, last_used_at, created_at
            FROM api_tokens
            WHERE workspace_id = ?
            ORDER BY created_at DESC
            """,
            (workspace_id,),
        ).fetchall()
    return {"tokens": [dict(r) for r in rows]}


@router.delete("/{workspace_id}/tokens/{token_id}")
async def revoke_api_token(
    workspace_id: str,
    token_id: str,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    require_workspace_role(workspace_id, user, "admin")
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM api_tokens WHERE id = ? AND workspace_id = ?",
            (token_id, workspace_id),
        )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="API token not found.")
    record_audit_event(
        action="workspace.api_token_revoked",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="api_token",
        target_id=token_id,
        ip_address=_client_ip(request),
    )
    return {"status": "revoked"}


@router.get("/{workspace_id}/audit")
async def get_workspace_audit(
    workspace_id: str,
    limit: int = 50,
    offset: int = 0,
    action_prefix: Optional[str] = None,
    user: AuthUser = Depends(require_user),
):
    require_workspace_role(workspace_id, user, "admin")
    return {
        "events": list_audit_events(
            workspace_id,
            limit=limit,
            offset=offset,
            action_prefix=action_prefix,
        )
    }
