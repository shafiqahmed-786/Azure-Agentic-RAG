from tests.conftest import auth_headers


def _upload(client, token, ws, kb):
    r = client.post(f"/api/v1/workspaces/{ws['id']}/knowledge-bases/{kb['id']}/documents",
                    files={"file": ("cats.txt", b"Cats are small furry animals that sleep all day. Cats love warm sunny spots.", "text/plain")},
                    headers=auth_headers(token))
    assert r.status_code == 201, r.text


def test_chat_returns_answer_and_citations(client, user_token, workspace, kb):
    _upload(client, user_token, workspace, kb)
    r = client.post(f"/api/v1/workspaces/{workspace['id']}/chat",
                    json={"workspace_id": workspace["id"], "knowledge_base_id": kb["id"], "message": "what do cats do"},
                    headers=auth_headers(user_token))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answer"] and body["trace_id"] and body["conversation_id"]
    assert body["citations"]  # retrieved chunk cited
    assert body["agent_runs"]


def test_chat_stream_events(client, user_token, workspace, kb):
    _upload(client, user_token, workspace, kb)
    r = client.post(f"/api/v1/workspaces/{workspace['id']}/chat/stream",
                    json={"workspace_id": workspace["id"], "knowledge_base_id": kb["id"], "message": "cats"},
                    headers=auth_headers(user_token))
    assert r.status_code == 200, r.text
    text = r.text
    assert "agent_start" in text and "done" in text and "token" in text


def test_conversation_list_rename(client, user_token, workspace, kb):
    r = client.post(f"/api/v1/workspaces/{workspace['id']}/chat",
                    json={"workspace_id": workspace["id"], "message": "hello"},
                    headers=auth_headers(user_token))
    conv_id = r.json()["conversation_id"]
    r = client.get(f"/api/v1/workspaces/{workspace['id']}/chat/conversations", headers=auth_headers(user_token))
    assert r.status_code == 200 and len(r.json()) == 1
    r = client.patch(f"/api/v1/workspaces/{workspace['id']}/chat/conversations/{conv_id}",
                     json={"title": "Renamed"}, headers=auth_headers(user_token))
    assert r.status_code == 200 and r.json()["title"] == "Renamed"
