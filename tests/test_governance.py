from fastapi.testclient import TestClient

from api import auth, db
from api.main import app


def test_governance_templates_quotas_tickets_and_analytics(tmp_path, monkeypatch):
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", str(tmp_path / "gov.db"))
    db.reset_db_cache()
    db.init_db()
    auth.reset_auth_rate_limits()

    client = TestClient(app)
    client.post("/api/v1/auth/register", json={"email": "admin@deftly.dev", "password": "password1234"})
    ws = client.post("/api/v1/workspaces", json={"name": "Studio", "slug": "studio-one"}).json()["workspace"]
    ws_id = ws["id"]

    # Set tight quota and max file size
    upd = client.patch(
        f"/api/v1/workspaces/{ws_id}",
        json={
            "max_file_bytes": 5000,
            "workspace_quota_bytes": 1024 * 1024,
            "user_quota_bytes": 1024 * 1024,
            "share_title": "Studio Drop",
            "accent_color": "#0ea5e9",
        },
    )
    assert upd.status_code == 200

    tpl = client.post(
        f"/api/v1/workspaces/{ws_id}/templates",
        json={
            "name": "Client Deliverable",
            "max_file_bytes": 4000,
            "expiry_seconds": 3600,
            "require_password": True,
            "recipient_mode": "single_use",
        },
    )
    assert tpl.status_code == 201
    tpl_id = tpl.json()["template"]["id"]

    rm = client.post(
        f"/api/v1/workspaces/{ws_id}/rooms",
        json={"label": "Q4 Assets", "template_id": tpl_id},
    )
    assert rm.status_code == 201
    room_id = rm.json()["room"]["room_id"]
    ticket = rm.json()["ticket"]

    # Public share-info exposes branding & policy without secrets
    pub = client.get(f"/api/v1/rooms/{room_id}/share-info")
    assert pub.status_code == 200
    assert pub.json()["managed"] is True
    assert pub.json()["share_title"] == "Studio Drop"
    assert pub.json()["max_file_bytes"] == 4000

    # WebSocket accepts valid managed room ticket and rejects tampered ticket
    with client.websocket_connect("/ws") as ws_conn:
        ws_conn.send_json({"type": "register", "v": 2, "id": room_id, "token": "a" * 24, "ticket": ticket})
        reg = ws_conn.receive_json()
        assert reg["type"] == "registered"

    with client.websocket_connect("/ws") as bad_ws:
        bad_ws.send_json({"type": "register", "v": 2, "id": room_id, "token": "b" * 24, "ticket": ticket + "tamper"})
        err = bad_ws.receive_json()
        assert err["code"] == "invalid-ticket"

    # Oversized transfer rejected (413)
    too_big = client.post(
        f"/api/v1/workspaces/{ws_id}/rooms/{room_id}/transfers",
        json={"file_count": 1, "total_bytes": 4500, "status": "completed"},
    )
    assert too_big.status_code == 413

    # Valid transfer succeeds, second download blocked by single_use max_downloads=1
    ok = client.post(
        f"/api/v1/workspaces/{ws_id}/rooms/{room_id}/transfers",
        json={"file_count": 2, "total_bytes": 3000, "status": "completed"},
    )
    assert ok.status_code == 201

    second = client.post(
        f"/api/v1/workspaces/{ws_id}/rooms/{room_id}/transfers",
        json={"file_count": 1, "total_bytes": 500, "status": "completed"},
    )
    assert second.status_code == 403

    # Analytics reflects metadata
    ana = client.get(f"/api/v1/workspaces/{ws_id}/analytics")
    assert ana.status_code == 200
    assert ana.json()["summary"]["completed_transfers"] == 1
    assert ana.json()["summary"]["total_bytes"] == 3000
