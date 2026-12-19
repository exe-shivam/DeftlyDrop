from fastapi.testclient import TestClient

from api import auth, db
from api.main import app


def _setup_test_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DEFTLYDROP_DB_PATH", str(tmp_path / "auth_test.db"))
    db.reset_db_cache()
    db.init_db()
    auth.reset_auth_rate_limits()


def test_register_login_me_and_logout(tmp_path, monkeypatch):
    _setup_test_db(tmp_path, monkeypatch)
    client = TestClient(app)

    r = client.post(
        "/api/v1/auth/register",
        json={"email": "shivam@deftly.dev", "password": "correct-horse-battery", "display_name": "Shivam"},
    )
    assert r.status_code == 201
    assert r.json()["user"]["email"] == "shivam@deftly.dev"
    assert auth.SESSION_COOKIE_NAME in client.cookies

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["display_name"] == "Shivam"

    out = client.post("/api/v1/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

    bad = client.post(
        "/api/v1/auth/login",
        json={"email": "shivam@deftly.dev", "password": "wrong-password"},
    )
    assert bad.status_code == 401

    ok = client.post(
        "/api/v1/auth/login",
        json={"email": "shivam@deftly.dev", "password": "correct-horse-battery"},
    )
    assert ok.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200


def test_duplicate_email_rejected_and_rate_limit_enforced(tmp_path, monkeypatch):
    _setup_test_db(tmp_path, monkeypatch)
    monkeypatch.setattr(auth, "_AUTH_MAX_ATTEMPTS", 3)
    client = TestClient(app)

    r1 = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@deftly.dev", "password": "password1234"},
    )
    assert r1.status_code == 201

    r2 = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@deftly.dev", "password": "password1234"},
    )
    assert r2.status_code == 409

    # 3rd attempt hits limit on 4th
    client.post("/api/v1/auth/login", json={"email": "alice@deftly.dev", "password": "bad"})
    r4 = client.post("/api/v1/auth/login", json={"email": "alice@deftly.dev", "password": "bad"})
    assert r4.status_code == 429
