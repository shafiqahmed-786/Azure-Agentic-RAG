from tests.conftest import auth_headers, make_user


def _setup(client):
    owner_tok, _ = make_user(client, "owner@test.com")
    r = client.post("/api/v1/workspaces", json={"name": "WS"}, headers=auth_headers(owner_tok))
    ws = r.json()
    viewer_tok, _ = make_user(client, "viewer@test.com")
    # owner adds viewer as viewer
    viewer_id = client.get("/api/v1/auth/me", headers=auth_headers(viewer_tok)).json()["id"]
    r = client.post(f"/api/v1/workspaces/{ws['id']}/members",
                    json={"user_id": viewer_id, "role": "viewer"}, headers=auth_headers(owner_tok))
    assert r.status_code == 201, r.text
    r = client.post(f"/api/v1/workspaces/{ws['id']}/knowledge-bases", json={"name": "KB"},
                    headers=auth_headers(owner_tok))
    kb = r.json()
    return owner_tok, viewer_tok, ws, kb


def test_viewer_cannot_upload(client):
    _, viewer_tok, ws, kb = _setup(client)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents",
                    files={"file": ("a.txt", b"hello world", "text/plain")}, headers=auth_headers(viewer_tok))
    assert r.status_code == 403, r.text


def test_viewer_can_read(client):
    _, viewer_tok, ws, kb = _setup(client)
    r = client.get(f"/api/v1/workspaces/{ws['id']}/knowledge-bases", headers=auth_headers(viewer_tok))
    assert r.status_code == 200


def test_cross_workspace_403(client):
    owner_tok, _, ws, _ = _setup(client)
    outsider_tok, _ = make_user(client, "outsider@test.com")
    r = client.get(f"/api/v1/workspaces/{ws['id']}", headers=auth_headers(outsider_tok))
    assert r.status_code == 403
    r = client.get("/api/v1/workspaces/00000000-0000-0000-0000-000000000000", headers=auth_headers(outsider_tok))
    assert r.status_code == 404
