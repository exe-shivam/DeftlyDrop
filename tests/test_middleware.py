from fastapi.testclient import TestClient

from api.main import app


def test_request_id_and_security_headers_attached():
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"].startswith("req_")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "same-origin"
    assert resp.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    assert resp.headers["Cache-Control"] == "no-store"


def test_valid_incoming_request_id_propagated_and_invalid_replaced():
    client = TestClient(app)
    ok = client.get("/api/health", headers={"X-Request-ID": "trace-abc-123"})
    assert ok.headers["X-Request-ID"] == "trace-abc-123"

    bad = client.get("/api/health", headers={"X-Request-ID": "bad\nid\r\ninjection"})
    assert bad.headers["X-Request-ID"].startswith("req_")
