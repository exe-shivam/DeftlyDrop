from fastapi.testclient import TestClient

from api import auth, db
from api.main import app


def _new_client(tmp_path, monkeypatch, name="ws.db"):
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", str(tmp_path / name))
    db.reset_db_cache()
    db.init_db()
    auth.reset_auth_rate_limits()


def test_workspace_rbac_invitations_and_cross_workspace_isolation(tmp_path, monkeypatch):
    _new_client(tmp_path, monkeypatch)
    owner_client = TestClient(app)
    member_client = TestClient(app)
    outsider_client = TestClient(app)

    owner_client.post("/api/v1/auth/register", json={"email": "owner@deftly.dev", "password": "password1234"})
    member_client.post("/api/v1/auth/register", json={"email": "member@deftly.dev", "password": "password1234"})
    outsider_client.post("/api/v1/auth/register", json={"email": "outsider@deftly.dev", "password": "password1234"})

    ws_resp = owner_client.post("/api/v1/workspaces", json={"name": "Deftly Core", "slug": "deftly-core"})
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["workspace"]["id"]

    # Outsider cannot read or update workspace
    assert outsider_client.get(f"/api/v1/workspaces/{ws_id}").status_code == 403
    assert outsider_client.patch(f"/api/v1/workspaces/{ws_id}", json={"name": "Hacked"}).status_code == 403

    # Owner invites member
    inv = owner_client.post(
        f"/api/v1/workspaces/{ws_id}/invitations",
        json={"email": "member@deftly.dev", "role": "member"},
    )
    assert inv.status_code == 201
    invite_token = inv.json()["invitation"]["invite_token"]

    # Outsider cannot accept member's invite
    assert outsider_client.post("/api/v1/workspaces/invitations/accept", json={"token": invite_token}).status_code == 403

    # Member accepts invite
    acc = member_client.post("/api/v1/workspaces/invitations/accept", json={"token": invite_token})
    assert acc.status_code == 200

    # Member can view workspace, but cannot modify admin settings or view audit logs
    assert member_client.get(f"/api/v1/workspaces/{ws_id}").status_code == 200
    assert member_client.patch(f"/api/v1/workspaces/{ws_id}", json={"name": "Renamed"}).status_code == 403
    assert member_client.get(f"/api/v1/workspaces/{ws_id}/audit").status_code == 403

    # Owner can view audit logs and remove member
    audit = owner_client.get(f"/api/v1/workspaces/{ws_id}/audit")
    assert audit.status_code == 200
    actions = [e["action"] for e in audit.json()["events"]]
    assert "workspace.created" in actions
    assert "workspace.member_joined" in actions
