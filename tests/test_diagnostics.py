from fastapi.testclient import TestClient

from api.main import app


def test_diagnostics_reports_db_and_turn_without_secrets():
    client = TestClient(app)
    resp = client.get("/api/v1/diagnostics")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"]["healthy"] is True
    assert body["database"]["journal_mode"].lower() == "wal"
    assert body["database"]["schema_version"] >= 1
    assert "port" in body["turn"]
    assert "ttl_seconds" in body["turn"]
    # Ensure secrets are never serialized.
    assert "secret" not in str(body).lower()
    assert "password" not in str(body).lower()
