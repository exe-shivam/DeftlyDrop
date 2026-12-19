import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api import auth, db, signaling
from api.main import app


def test_ws_origin_allowlist_blocks_disallowed_origin(monkeypatch):
    monkeypatch.setattr(signaling, "_ALLOWED_WS_ORIGINS", frozenset({"https://drop.deftly.dev"}))
    client = TestClient(app)

    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}):
            pass
    assert exc.value.code == signaling._CLOSE_INVALID_REGISTER

    with client.websocket_connect("/ws", headers={"origin": "https://drop.deftly.dev"}) as ws:
        ws.send_json({"type": "register", "v": 2, "id": "orig-test-1", "token": "t" * 24})
        assert ws.receive_json()["type"] == "registered"


def test_ws_rejects_revoked_managed_room_ticket(tmp_path, monkeypatch):
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", str(tmp_path / "ws_sec.db"))
    db.reset_db_cache()
    db.init_db()
    auth.reset_auth_rate_limits()
    monkeypatch.setattr(signaling, "_ALLOWED_WS_ORIGINS", frozenset())

    client = TestClient(app)
    client.post("/api/v1/auth/register", json={"email": "ws@deftly.dev", "password": "password1234"})
    ws_id = client.post("/api/v1/workspaces", json={"name": "WS Sec", "slug": "ws-sec"}).json()["workspace"]["id"]
    rm = client.post(f"/api/v1/workspaces/{ws_id}/rooms", json={"label": "Revoke Me"}).json()
    room_id = rm["room"]["room_id"]
    ticket = rm["ticket"]

    assert client.post(f"/api/v1/workspaces/{ws_id}/rooms/{room_id}/revoke").status_code == 200

    with client.websocket_connect("/ws") as ws_conn:
        ws_conn.send_json({"type": "register", "v": 2, "id": room_id, "token": "z" * 24, "ticket": ticket})
        err = ws_conn.receive_json()
        assert err["code"] == "invalid-ticket"
