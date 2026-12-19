import time
from fastapi.testclient import TestClient

from api import auth, db
from api.main import app


def test_quota_preflight_stale_expiration_and_template_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", str(tmp_path / "quota.db"))
    db.reset_db_cache()
    db.init_db()
    auth.reset_auth_rate_limits()

    client = TestClient(app)
    client.post("/api/v1/auth/register", json={"email": "q@deftly.dev", "password": "password1234"})
    ws_id = client.post("/api/v1/workspaces", json={"name": "Quota Lab", "slug": "quota-lab"}).json()["workspace"]["id"]
    client.patch(
        f"/api/v1/workspaces/{ws_id}",
        json={"max_file_bytes": 5000, "workspace_quota_bytes": 1024 * 1024, "user_quota_bytes": 1024 * 1024},
    )

    ok_check = client.post(f"/api/v1/workspaces/{ws_id}/quota/check", json={"bytes_requested": 4000})
    assert ok_check.status_code == 200
    assert ok_check.json()["allowed"] is True

    bad_check = client.post(f"/api/v1/workspaces/{ws_id}/quota/check", json={"bytes_requested": 9000})
    assert bad_check.json()["allowed"] is False
    assert "exceeds_max_file_bytes" in bad_check.json()["reasons"]

    # Create a room and force its expiry in the past.
    rm_id = client.post(f"/api/v1/workspaces/{ws_id}/rooms", json={"label": "Old"}).json()["room"]["room_id"]
    with db.get_conn() as conn:
        conn.execute("UPDATE managed_rooms SET expires_at = ? WHERE room_id = ?", (time.time() - 10, rm_id))

    exp = client.post(f"/api/v1/workspaces/{ws_id}/rooms/expire-stale")
    assert exp.status_code == 200
    assert exp.json()["expired_count"] == 1

    # Template creation & deletion
    tpl_id = client.post(
        f"/api/v1/workspaces/{ws_id}/templates",
        json={"name": "Temp", "max_file_bytes": 2048, "expiry_seconds": 600},
    ).json()["template"]["id"]
    assert client.delete(f"/api/v1/workspaces/{ws_id}/templates/{tpl_id}").status_code == 200
