"""End-to-end Mode B integration test spanning auth, RBAC, governance, /ws tickets, history, and audit."""

from fastapi.testclient import TestClient

from api import auth, db, ratelimit, signaling
from api.main import app


def test_full_mode_b_lifecycle_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", str(tmp_path / "e2e_lifecycle.db"))
    db.reset_db_cache()
    db.init_db()
    auth.reset_auth_rate_limits()
    ratelimit.api_limiter.reset()
    ratelimit.share_info_limiter.reset()
    monkeypatch.setattr(signaling, "_ALLOWED_WS_ORIGINS", frozenset())

    owner = TestClient(app)
    member = TestClient(app)

    # 1. Register owner & member
    assert owner.post("/api/v1/auth/register", json={"email": "lead@deftly.dev", "password": "password1234", "display_name": "Lead"}).status_code == 201
    member_id = member.post("/api/v1/auth/register", json={"email": "dev@deftly.dev", "password": "password1234", "display_name": "Dev"}).json()["user"]["id"]

    # 2. Create workspace & invite member
    ws_id = owner.post("/api/v1/workspaces", json={"name": "Deftly E2E", "slug": "deftly-e2e"}).json()["workspace"]["id"]
    invite_token = owner.post(f"/api/v1/workspaces/{ws_id}/invitations", json={"email": "dev@deftly.dev", "role": "member"}).json()["invitation"]["invite_token"]
    assert member.post("/api/v1/workspaces/invitations/accept", json={"token": invite_token}).status_code == 200

    # 3. Create reusable template & managed room
    tpl_id = owner.post(
        f"/api/v1/workspaces/{ws_id}/templates",
        json={"name": "Standard Drop", "max_file_bytes": 10000, "expiry_seconds": 3600, "recipient_mode": "anyone"},
    ).json()["template"]["id"]
    room_resp = member.post(f"/api/v1/workspaces/{ws_id}/rooms", json={"label": "Release Pack", "template_id": tpl_id}).json()
    room_id = room_resp["room"]["room_id"]
    ticket = room_resp["ticket"]

    # 4. Verify WebSocket registration accepts the signed room ticket
    with member.websocket_connect("/ws") as ws:
        ws.send_json({"type": "register", "v": 2, "id": room_id, "token": "m" * 24, "ticket": ticket})
        reg = ws.receive_json()
        assert reg["type"] == "registered"
        assert "expiresAt" in reg["ice"]

    # 5. Preflight quota check & transfer metadata logging
    pre = member.post(f"/api/v1/workspaces/{ws_id}/quota/check", json={"bytes_requested": 4096})
    assert pre.status_code == 200 and pre.json()["allowed"] is True
    assert member.post(
        f"/api/v1/workspaces/{ws_id}/rooms/{room_id}/transfers",
        json={"file_count": 3, "total_bytes": 4096, "status": "completed"},
    ).status_code == 201

    # 6. Export CSV history & check analytics + audit log + diagnostics
    csv_resp = owner.get(f"/api/v1/workspaces/{ws_id}/transfers?format=csv")
    assert csv_resp.status_code == 200 and room_id in csv_resp.text
    assert owner.get(f"/api/v1/workspaces/{ws_id}/analytics").json()["summary"]["total_bytes"] == 4096
    actions = {e["action"] for e in owner.get(f"/api/v1/workspaces/{ws_id}/audit").json()["events"]}
    assert {"workspace.created", "workspace.member_joined", "room.created"} <= actions
    assert owner.get("/api/v1/diagnostics").json()["status"] == "ok"

    # 7. Revoke room and confirm /ws refuses the previously valid ticket
    assert owner.post(f"/api/v1/workspaces/{ws_id}/rooms/{room_id}/revoke").status_code == 200
    with member.websocket_connect("/ws") as ws2:
        ws2.send_json({"type": "register", "v": 2, "id": room_id, "token": "n" * 24, "ticket": ticket})
        assert ws2.receive_json()["code"] == "invalid-ticket"

    # 8. Demote member and confirm member can no longer create rooms
    assert owner.patch(f"/api/v1/workspaces/{ws_id}/members/{member_id}/role", json={"role": "viewer"}).status_code == 200
    assert member.post(f"/api/v1/workspaces/{ws_id}/rooms", json={"label": "Denied"}).status_code == 403
