import jwt

from app.config import settings

ACCOUNT = {"email": "New@Example.com", "name": "New", "password": "a-long-password"}


def test_register_login_me_logout(client):
    created = client.post("/api/v1/auth/register", json=ACCOUNT)
    assert created.status_code == 201
    assert "HttpOnly" in created.headers["set-cookie"]
    assert client.get("/api/v1/auth/me").json()["email"] == "new@example.com"

    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/auth/me").status_code == 401

    wrong = client.post("/api/v1/auth/login", json=ACCOUNT | {"password": "nope"})
    assert wrong.status_code == 401
    assert client.post("/api/v1/auth/login", json=ACCOUNT).status_code == 200


def test_duplicate_email_is_a_conflict(client):
    client.post("/api/v1/auth/register", json=ACCOUNT)
    again = client.post("/api/v1/auth/register", json=ACCOUNT)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "conflict"
    assert again.json()["request_id"] == again.headers["x-request-id"]


def test_registering_cannot_choose_a_role(client):
    body = client.post("/api/v1/auth/register", json=ACCOUNT | {"role": "admin"}).json()
    assert body["user"]["role"] != "admin"


def test_forged_and_unsigned_tokens_are_rejected(client, make_user):
    user, _ = make_user()
    claims = {"sub": user.id, "aud": "session", "exp": 9999999999}
    forged = [
        jwt.encode(claims, "x" * 40, algorithm="HS256"),
        jwt.encode(claims, None, algorithm="none"),
        jwt.encode(claims | {"aud": "other"}, settings.secret_key, algorithm="HS256"),
    ]
    for token in forged:
        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401


def test_login_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "login_attempts_per_minute", 3)
    codes = [
        client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "x"}).status_code
        for _ in range(8)
    ]
    assert codes[:3] == [401] * 3
    assert 429 in codes


def test_health(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json()["checks"]["database"] == "ok"
