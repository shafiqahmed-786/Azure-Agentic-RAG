from tests.conftest import auth_headers


def test_upload_txt_indexed(client, user_token, workspace, kb):
    r = client.post(f"/api/v1/workspaces/{workspace['id']}/knowledge-bases/{kb['id']}/documents",
                    files={"file": ("notes.txt", b"The quick brown fox jumps over the lazy dog. " * 20, "text/plain")},
                    headers=auth_headers(user_token))
    assert r.status_code == 201, r.text
    assert r.json()["status"] in ("indexed", "queued", "processing")
    # synchronous fallback should have indexed it
    doc_id = r.json()["id"]
    r2 = client.get(f"/api/v1/workspaces/{workspace['id']}/knowledge-bases/{kb['id']}/documents/{doc_id}",
                    headers=auth_headers(user_token))
    assert r2.json()["status"] == "indexed"


def test_upload_reject_exe(client, user_token, workspace, kb):
    r = client.post(f"/api/v1/workspaces/{workspace['id']}/knowledge-bases/{kb['id']}/documents",
                    files={"file": ("bad.exe", b"MZ...", "application/octet-stream")},
                    headers=auth_headers(user_token))
    assert r.status_code == 400
