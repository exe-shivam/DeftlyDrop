"""Authentication, session management, API tokens, and auth rate limiting for Mode B."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from api.audit import record_audit_event
from api.db import get_conn

SESSION_COOKIE_NAME = "deftlydrop_session"
_SESSION_TTL_SECONDS = int(os.getenv("DEFTLYDROP_SESSION_TTL_SECONDS", str(7 * 86400)))
_PBKDF2_ITERATIONS = 600_000
_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")

# Per-IP auth rate limiter (sliding 60s window).
_AUTH_WINDOW_SECONDS = 60.0
_AUTH_MAX_ATTEMPTS = int(os.getenv("DEFTLYDROP_AUTH_RATE_LIMIT", "20"))
_auth_attempts: dict[str, list[float]] = defaultdict(list)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@dataclass(frozen=True)
class AuthUser:
    id: str
    email: str
    display_name: str
    is_active: bool
    api_token_workspace_id: Optional[str] = None
    api_token_role: Optional[str] = None


def hash_password(password: str) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a 16-byte random salt."""
    if len(password) < 8 or len(password) > 256:
        raise ValueError("Password must be between 8 and 256 characters.")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return (
        f"pbkdf2_sha256${_PBKDF2_ITERATIONS}$"
        f"{base64.b64encode(salt).decode()}$"
        f"{base64.b64encode(dk).decode()}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time verification against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        scheme, iter_s, salt_b64, dk_b64 = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_s)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
    except Exception:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def hash_token(raw_token: str) -> str:
    """SHA-256 hex digest of a session or API token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


def _check_auth_rate_limit(ip: str) -> None:
    now = time.monotonic()
    cutoff = now - _AUTH_WINDOW_SECONDS
    bucket = _auth_attempts[ip]
    bucket[:] = [t for t in bucket if t >= cutoff]
    if len(bucket) >= _AUTH_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please wait a minute and retry.",
        )
    bucket.append(now)


def reset_auth_rate_limits() -> None:
    _auth_attempts.clear()


def _set_session_cookie(response: Response, raw_token: str, request: Request) -> None:
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=_SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )


def create_session(user_id: str, ip_address: str = "") -> str:
    raw_token = secrets.token_urlsafe(32)
    now = time.time()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO sessions (id, token_hash, user_id, expires_at, created_at, ip_address)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                f"ses_{secrets.token_hex(12)}",
                hash_token(raw_token),
                user_id,
                now + _SESSION_TTL_SECONDS,
                now,
                ip_address[:64],
            ),
        )
    return raw_token


def get_optional_user(request: Request) -> Optional[AuthUser]:
    """Resolve user from Bearer API token or HttpOnly session cookie."""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_token = auth_header[7:].strip()
        if not raw_token:
            return None
        th = hash_token(raw_token)
        now = time.time()
        with get_conn() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.email, u.display_name, u.is_active,
                       t.id AS token_id, t.workspace_id, t.role, t.expires_at
                FROM api_tokens t
                JOIN users u ON u.id = t.user_id
                WHERE t.token_hash = ?
                """,
                (th,),
            ).fetchone()
            if not row or not row["is_active"]:
                return None
            if row["expires_at"] is not None and row["expires_at"] < now:
                return None
            conn.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (now, row["token_id"]))
            return AuthUser(
                id=row["id"],
                email=row["email"],
                display_name=row["display_name"],
                is_active=bool(row["is_active"]),
                api_token_workspace_id=row["workspace_id"],
                api_token_role=row["role"],
            )

    raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_cookie:
        return None
    th = hash_token(raw_cookie)
    now = time.time()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.email, u.display_name, u.is_active, s.expires_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (th,),
        ).fetchone()
        if not row or not row["is_active"] or row["expires_at"] < now:
            return None
        return AuthUser(
            id=row["id"],
            email=row["email"],
            display_name=row["display_name"],
            is_active=bool(row["is_active"]),
        )


def require_user(user: Optional[AuthUser] = Depends(get_optional_user)) -> AuthUser:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return user


def bootstrap_admin_from_env() -> None:
    """Optionally provision an initial admin account from environment variables."""
    email = os.getenv("DEFTLYDROP_ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("DEFTLYDROP_ADMIN_PASSWORD", "")
    if not email or not password:
        return
    if not _EMAIL_RE.fullmatch(email):
        return
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            return
        user_id = f"usr_{secrets.token_hex(12)}"
        conn.execute(
            """
            INSERT INTO users (id, email, display_name, password_hash, is_active, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (user_id, email, "Workspace Admin", hash_password(password), time.time()),
        )


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=256)
    display_name: str = Field(default="", max_length=80)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=256)


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, request: Request, response: Response):
    ip = _client_ip(request)
    _check_auth_rate_limit(ip)
    email = payload.email.strip().lower()
    if not _EMAIL_RE.fullmatch(email):
        raise HTTPException(status_code=400, detail="Invalid email address.")
    display_name = payload.display_name.strip() or email.split("@", 1)[0][:40]
    pw_hash = hash_password(payload.password)
    user_id = f"usr_{secrets.token_hex(12)}"
    now = time.time()

    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        conn.execute(
            """
            INSERT INTO users (id, email, display_name, password_hash, is_active, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (user_id, email, display_name, pw_hash, now),
        )

    raw_session = create_session(user_id, ip)
    _set_session_cookie(response, raw_session, request)
    record_audit_event(
        action="auth.register",
        actor_id=user_id,
        target_type="user",
        target_id=user_id,
        ip_address=ip,
        details={"email": email},
    )
    return {
        "user": {"id": user_id, "email": email, "display_name": display_name},
    }


@router.post("/login")
async def login(payload: LoginRequest, request: Request, response: Response):
    ip = _client_ip(request)
    _check_auth_rate_limit(ip)
    email = payload.email.strip().lower()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, email, display_name, password_hash, is_active FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    if not row or not row["is_active"] or not verify_password(payload.password, row["password_hash"]):
        record_audit_event(
            action="auth.login_failed",
            target_type="user",
            ip_address=ip,
            details={"email": email},
        )
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    raw_session = create_session(row["id"], ip)
    _set_session_cookie(response, raw_session, request)
    record_audit_event(
        action="auth.login",
        actor_id=row["id"],
        target_type="user",
        target_id=row["id"],
        ip_address=ip,
    )
    return {
        "user": {
            "id": row["id"],
            "email": row["email"],
            "display_name": row["display_name"],
        }
    }


@router.post("/logout")
async def logout(request: Request, response: Response):
    raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_cookie:
        th = hash_token(raw_cookie)
        with get_conn() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (th,))
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return {"status": "ok"}


@router.get("/me")
async def me(user: AuthUser = Depends(require_user)):
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
        }
    }
