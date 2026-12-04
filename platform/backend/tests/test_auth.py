from tests.conftest import auth_headers, make_user


def test_register_login_refresh_me(client):
    token, refresh = make_user(client, "auth@test.com")
    r = client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert r.status_code == 200 and r.json()["email"] == "auth@test.com"
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 200 and r.json()["access_token"]
    r = client.post("/api/v1/auth/logout")
    assert r.status_code == 200


def test_wrong_password(client):
    make_user(client, "wrong@test.com")
    r = client.post("/api/v1/auth/login", json={"email": "wrong@test.com", "password": "nope-nope-nope"})
    assert r.status_code == 401


def test_duplicate_register(client):
    make_user(client, "dup@test.com")
    r = client.post("/api/v1/auth/register", json={"email": "dup@test.com", "password": "password123"})
    assert r.status_code == 400


def test_protected_401(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/workspaces").status_code == 401
    assert client.get("/api/v1/users/me", headers={"Authorization": "Bearer bad.token.here"}).status_code == 401
