from fastapi.testclient import TestClient

from api import auth, db
from api.main import app


def test_transfer_history_filtering_and_safe_csv_export(tmp_path, monkeypatch):
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", str(tmp_path / "hist.db"))
    db.reset_db_cache()
    db.init_db()
    auth.reset_auth_rate_limits()

    client = TestClient(app)
    client.post("/api/v1/auth/register", json={"email": "hist@deftly.dev", "password": "password1234"})
    ws_id = client.post("/api/v1/workspaces", json={"name": "Hist Lab", "slug": "hist-lab"}).json()["workspace"]["id"]
    room_id = client.post(f"/api/v1/workspaces/{ws_id}/rooms", json={"label": "Batch"}).json()["room"]["room_id"]

    client.post(f"/api/v1/workspaces/{ws_id}/rooms/{room_id}/transfers", json={"file_count": 1, "total_bytes": 100, "status": "completed"})
    client.post(f"/api/v1/workspaces/{ws_id}/rooms/{room_id}/transfers", json={"file_count": 2, "total_bytes": 200, "status": "failed", "error_code": "=SUM(1,2)"})

    all_json = client.get(f"/api/v1/workspaces/{ws_id}/transfers")
    assert all_json.status_code == 200
    assert all_json.json()["total"] == 2

    only_failed = client.get(f"/api/v1/workspaces/{ws_id}/transfers?status=failed")
    assert only_failed.json()["total"] == 1
    assert only_failed.json()["transfers"][0]["status"] == "failed"

    csv_resp = client.get(f"/api/v1/workspaces/{ws_id}/transfers?format=csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    # Formula injection must be neutralized with leading single quote.
    assert "'=SUM(1,2)" in csv_resp.text
