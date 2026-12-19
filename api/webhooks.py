"""Outbound webhook subscriptions and SSRF-safe delivery with HMAC-SHA256 signatures."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from api.audit import record_audit_event
from api.auth import AuthUser, require_user
from api.db import get_conn
from api.workspaces import require_workspace_role

ALLOWED_WEBHOOK_EVENTS = frozenset(
    {
        "room.created",
        "room.revoked",
        "transfer.completed",
        "transfer.failed",
        "member.invited",
        "member.joined",
    }
)

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/webhooks", tags=["webhooks"])


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(newurl, code, "Redirects are disabled for webhooks", headers, fp)


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or ip_obj in ipaddress.ip_network("100.64.0.0/10")  # CGNAT
        if isinstance(ip_obj, ipaddress.IPv4Address)
        else (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        )
    )


def validate_webhook_url(raw_url: str, *, resolve_dns: bool = True) -> str:
    """Validate webhook URL scheme and block private/loopback/link-local/metadata destinations."""
    parsed = urlparse(raw_url.strip())
    allow_http = os.getenv("DEFTLYDROP_ALLOW_HTTP_WEBHOOKS") == "1"
    allowed_schemes = ("https", "http") if allow_http else ("https",)
    if parsed.scheme not in allowed_schemes:
        raise ValueError(f"Webhook URL scheme must be {', '.join(allowed_schemes)}.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Webhook URL must have a valid hostname and no embedded credentials.")

    host = parsed.hostname.strip("[]").lower()
    if host in ("localhost", "metadata.google.internal", "metadata"):
        raise ValueError("Webhook host is forbidden.")

    # Direct IP literal check.
    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_forbidden_ip(ip_obj):
            raise ValueError("Webhook target IP is in a forbidden private/reserved range.")
        return raw_url.strip()
    except ValueError as exc:
        if "forbidden" in str(exc):
            raise

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except socket.gaierror:
            raise ValueError("Webhook hostname could not be resolved.") from None
        if not infos:
            raise ValueError("Webhook hostname returned no addresses.")
        for info in infos:
            addr = info[4][0]
            ip_obj = ipaddress.ip_address(addr.split("%")[0])
            if _is_forbidden_ip(ip_obj):
                raise ValueError("Webhook hostname resolves to a forbidden private/reserved IP.")

    return raw_url.strip()


def sign_webhook_payload(secret: str, timestamp: int, body: bytes) -> str:
    msg = f"{timestamp}.".encode("ascii") + body
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def deliver_webhook(webhook_id: str, url: str, signing_secret: str, event_type: str, payload: dict) -> dict:
    """Synchronously deliver a signed webhook event after re-validating SSRF constraints."""
    delivery_id = f"whd_{secrets.token_hex(12)}"
    now = time.time()
    try:
        safe_url = validate_webhook_url(url, resolve_dns=True)
    except ValueError as exc:
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO webhook_deliveries (id, webhook_id, event_type, status_code, success, error, delivered_at)
                VALUES (?, ?, ?, 0, 0, ?, ?)
                """,
                (delivery_id, webhook_id, event_type, str(exc)[:200], now),
            )
        return {"id": delivery_id, "success": False, "status_code": 0, "error": str(exc)}

    body = json.dumps(
        {"id": delivery_id, "event": event_type, "timestamp": int(now), "data": payload},
        separators=(",", ":"),
    ).encode("utf-8")
    sig = sign_webhook_payload(signing_secret, int(now), body)
    req = urllib.request.Request(
        safe_url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": "DeftlyDrop-Webhook/1.0",
            "X-DeftlyDrop-Event": event_type,
            "X-DeftlyDrop-Timestamp": str(int(now)),
            "X-DeftlyDrop-Signature": f"sha256={sig}",
        },
    )
    opener = urllib.request.build_opener(_NoRedirectHandler())
    status_code = 0
    success = False
    err_msg = ""
    try:
        with opener.open(req, timeout=5.0) as resp:
            status_code = int(resp.status)
            success = 200 <= status_code < 300
    except urllib.error.HTTPError as exc:
        status_code = int(exc.code)
        err_msg = f"HTTP {exc.code}"
    except Exception as exc:
        err_msg = str(exc)[:200]

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO webhook_deliveries (id, webhook_id, event_type, status_code, success, error, delivered_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (delivery_id, webhook_id, event_type, status_code, int(success), err_msg, now),
        )
    return {"id": delivery_id, "success": success, "status_code": status_code, "error": err_msg}


class CreateWebhookRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=512)
    events: list[str] = Field(..., min_length=1, max_length=10)


@router.get("")
async def list_webhooks(workspace_id: str, user: AuthUser = Depends(require_user)):
    require_workspace_role(workspace_id, user, "admin")
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, workspace_id, url, events_json, is_active, created_by, created_at
            FROM webhook_subscriptions
            WHERE workspace_id = ?
            ORDER BY created_at DESC
            """,
            (workspace_id,),
        ).fetchall()
    return {
        "webhooks": [
            {
                "id": r["id"],
                "url": r["url"],
                "events": json.loads(r["events_json"]),
                "is_active": bool(r["is_active"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_webhook(
    workspace_id: str,
    payload: CreateWebhookRequest,
    request: Request,
    user: AuthUser = Depends(require_user),
):
    require_workspace_role(workspace_id, user, "admin")
    for ev in payload.events:
        if ev not in ALLOWED_WEBHOOK_EVENTS:
            raise HTTPException(status_code=400, detail=f"Unsupported webhook event: {ev}")
    try:
        safe_url = validate_webhook_url(payload.url, resolve_dns=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    wh_id = f"wh_{secrets.token_hex(12)}"
    signing_secret = f"whsec_{secrets.token_urlsafe(24)}"
    now = time.time()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO webhook_subscriptions
                (id, workspace_id, url, events_json, signing_secret, is_active, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (wh_id, workspace_id, safe_url, json.dumps(sorted(set(payload.events))), signing_secret, user.id, now),
        )
    record_audit_event(
        action="webhook.created",
        workspace_id=workspace_id,
        actor_id=user.id,
        target_type="webhook",
        target_id=wh_id,
        ip_address=(request.client.host if request.client else "")[:64],
        details={"url": safe_url, "events": sorted(set(payload.events))},
    )
    return {
        "webhook": {
            "id": wh_id,
            "url": safe_url,
            "events": sorted(set(payload.events)),
            "is_active": True,
            "signing_secret": signing_secret,
            "created_at": now,
        }
    }


@router.delete("/{webhook_id}")
async def delete_webhook(
    workspace_id: str,
    webhook_id: str,
    user: AuthUser = Depends(require_user),
):
    require_workspace_role(workspace_id, user, "admin")
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM webhook_subscriptions WHERE id = ? AND workspace_id = ?",
            (webhook_id, workspace_id),
        )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Webhook not found.")
    return {"status": "deleted"}
