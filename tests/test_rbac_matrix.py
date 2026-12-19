from fastapi.testclient import TestClient

from api import auth, db
from api.main import app


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", str(tmp_path / "rbac.db"))
    db.reset_db_cache()
    db.init_db()
    auth.reset_auth_rate_limits()


def test_rbac_role_updates_prevent_escalation_and_clamp_tokens(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    owner = TestClient(app)
    admin = TestClient(app)
    member = TestClient(app)

    owner_id = owner.post("/api/v1/auth/register", json={"email": "own@deftly.dev", "password": "password1234"}).json()["user"]["id"]
    admin_id = admin.post("/api/v1/auth/register", json={"email": "adm@deftly.dev", "password": "password1234"}).json()["user"]["id"]
    member_id = member.post("/api/v1/auth/register", json={"email": "mem@deftly.dev", "password": "password1234"}).json()["user"]["id"]

    ws_id = owner.post("/api/v1/workspaces", json={"name": "RBAC Lab", "slug": "rbac-lab"}).json()["workspace"]["id"]

    inv_adm = owner.post(f"/api/v1/workspaces/{ws_id}/invitations", json={"email": "adm@deftly.dev", "role": "admin"}).json()["invitation"]["invite_token"]
    inv_mem = owner.post(f"/api/v1/workspaces/{ws_id}/invitations", json={"email": "mem@deftly.dev", "role": "member"}).json()["invitation"]["invite_token"]
    admin.post("/api/v1/workspaces/invitations/accept", json={"token": inv_adm})
    member.post("/api/v1/workspaces/invitations/accept", json={"token": inv_mem})

    # Member mints a member-scoped token.
    tok = member.post(f"/api/v1/workspaces/{ws_id}/tokens", json={"name": "Upload", "role": "member"}).json()["token"]["secret"]

    # Admin cannot modify owner or promote member to admin.
    assert admin.patch(f"/api/v1/workspaces/{ws_id}/members/{owner_id}/role", json={"role": "viewer"}).status_code == 400
    assert admin.patch(f"/api/v1/workspaces/{ws_id}/members/{member_id}/role", json={"role": "admin"}).status_code == 403

    # Owner demotes member to viewer; member's token must be clamped to viewer too.
    assert owner.patch(f"/api/v1/workspaces/{ws_id}/members/{member_id}/role", json={"role": "viewer"}).status_code == 200
    room_attempt = member.post(
        f"/api/v1/workspaces/{ws_id}/rooms",
        json={"label": "Blocked"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert room_attempt.status_code == 403

    # Owner can demote admin cleanly.
    assert owner.patch(f"/api/v1/workspaces/{ws_id}/members/{admin_id}/role", json={"role": "member"}).status_code == 200
    assert admin.get(f"/api/v1/workspaces/{ws_id}/audit").status_code == 403
