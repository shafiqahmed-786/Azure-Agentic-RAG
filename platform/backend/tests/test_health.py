def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["provider"] == "mock"
    assert body["database"] in ("ok", "unavailable")
    assert body["redis"] in ("ok", "unavailable")


def test_root(client):
    r = client.get("/")
    assert r.status_code == 200 and r.json()["version"] == "2.0.0"


def test_legacy_invoke_mock(client):
    r = client.post("/invoke", json={"query": "what do cats eat"})
    assert r.status_code == 200, r.text
    assert r.json()["answer"]


def test_providers_no_secrets(client):
    r = client.get("/api/v1/providers")
    assert r.status_code == 200
    assert "AZURE_OPENAI_API_KEY" not in r.text
    assert r.json()["active_provider"] == "mock"
