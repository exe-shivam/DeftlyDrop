"""Safe runtime diagnostics endpoint for WebRTC, TURN configuration, and SQLite health.

Never exposes SECRET_KEY, signing secrets, user emails, or room keys.
"""

from __future__ import annotations

import os
import time
from fastapi import APIRouter

from api import signaling
from api.db import get_conn

router = APIRouter(prefix="/api/v1/diagnostics", tags=["diagnostics"])


@router.get("")
async def get_diagnostics():
    """Return non-sensitive health and configuration diagnostics for operators."""
    db_ok = False
    journal_mode = ""
    schema_version = 0
    try:
        with get_conn() as conn:
            journal_mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0])
            row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
            schema_version = int(row[0] or 0)
            db_ok = True
    except Exception:
        db_ok = False

    turn_host = os.getenv("TURN_HOST") or None
    turn_port = signaling._TURN_PORT
    turn_ttl = signaling._TURN_TTL_SECONDS
    turn_external_ip_set = bool(os.getenv("TURN_EXTERNAL_IP"))

    return {
        "status": "ok" if db_ok else "degraded",
        "timestamp": int(time.time()),
        "version": signaling._APP_VERSION,
        "database": {
            "healthy": db_ok,
            "journal_mode": journal_mode,
            "schema_version": schema_version,
        },
        "turn": {
            "custom_host_configured": turn_host is not None,
            "port": turn_port,
            "ttl_seconds": turn_ttl,
            "external_ip_configured": turn_external_ip_set,
        },
        "signaling": signaling.registry_stats(),
    }
