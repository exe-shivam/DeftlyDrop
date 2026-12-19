import pytest
from fastapi.testclient import TestClient

from api import auth, db, webhooks
from api.audit import redact_details
from api.main import app


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com/hook",
        "https://127.0.0.1/hook",
        "https://localhost/hook",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.5/internal",
        "https://192.168.1.10/admin",
        "https://172.16.0.1/hook",
        "https://[::1]/hook",
        "https://user:pass@example.com/hook",
        "https://metadata.google.internal/computeMetadata/v1/",
    ],
)
def test_webhook_ssrf_blocks_dangerous_urls(bad_url):
    with pytest.raises(ValueError):
        webhooks.validate_webhook_url(bad_url, resolve_dns=False)


def test_audit_redacts_secrets():
    cleaned = redact_details(
        {
            "email": "user@deftly.dev",
            "password": "my-secret-password",
            "nested": {"room_key": "abc", "safe": 42},
        }
    )
    assert cleaned["email"] == "user@deftly.dev"
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["nested"]["room_key"] == "[REDACTED]"
    assert cleaned["nested"]["safe"] == 42


def test_api_token_scoping_prevents_cross_workspace_access(tmp_path, monkeypatch):
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", str(tmp_path / "sec.db"))
    db.reset_db_cache()
    db.init_db()
    auth.reset_auth_rate_limits()

    client = TestClient(app)
    client.post("/api/v1/auth/register", json={"email": "u1@deftly.dev", "password": "password1234"})
    ws1 = client.post("/api/v1/workspaces", json={"name": "WS One", "slug": "ws-one"}).json()["workspace"]["id"]
    ws2 = client.post("/api/v1/workspaces", json={"name": "WS Two", "slug": "ws-two"}).json()["workspace"]["id"]

    tok = client.post(
        f"/api/v1/workspaces/{ws1}/tokens",
        json={"name": "CI Token", "role": "member"},
    ).json()["token"]["secret"]

    headers = {"Authorization": f"Bearer {tok}"}
    assert client.get(f"/api/v1/workspaces/{ws1}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws2}", headers=headers).status_code == 403
    assert client.patch(f"/api/v1/workspaces/{ws1}", headers=headers, json={"name": "Nope"}).status_code == 403
