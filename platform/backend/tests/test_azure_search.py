"""Azure AI Search vector store tests (mocked httpx only)."""
import httpx
import pytest

from app.config import get_settings
from app.services.providers import ProviderNotConfigured
from app.services.vectorstore import (
    AzureSearchVectorStore, build_odata_filter, get_vector_store)


class FakeResp:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=None, response=self)


@pytest.fixture
def search_env(monkeypatch):
    monkeypatch.setenv("AZURE_SEARCH_ENDPOINT", "https://example.search.windows.net")
    monkeypatch.setenv("AZURE_SEARCH_KEY", "fake-search-key")
    monkeypatch.setenv("AZURE_SEARCH_INDEX", "chunks")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_unconfigured_raises(monkeypatch):
    monkeypatch.delenv("AZURE_SEARCH_ENDPOINT", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ProviderNotConfigured):
            AzureSearchVectorStore()
    finally:
        get_settings.cache_clear()


def test_build_odata_filter():
    assert build_odata_filter(None) is None
    assert build_odata_filter({}) is None
    f = build_odata_filter({"workspace_id": "ws1", "knowledge_base_id": "kb1", "document_id": "d1"})
    assert f == "workspace_id eq 'ws1' and knowledge_base_id eq 'kb1' and document_id eq 'd1'"
    assert build_odata_filter({"workspace_id": "o'brien"}) == "workspace_id eq 'o''brien'"
    # client query text is never a filter input: only the three server fields
    assert "search" not in build_odata_filter({"workspace_id": "ws1"})


def test_create_index_schema(monkeypatch, search_env):
    seen = {}

    def fake_put(url, headers=None, json=None, timeout=None):
        seen.update(url=url, body=json)
        return FakeResp(200, {"name": "chunks"})
    monkeypatch.setattr(httpx, "put", fake_put)
    store = AzureSearchVectorStore()
    store.create_index()
    assert "indexes/chunks" in seen["url"]
    fields = {f["name"]: f for f in seen["body"]["fields"]}
    assert fields["id"]["key"] is True
    assert fields["embedding"]["dimensions"] == 1536
    assert fields["workspace_id"]["filterable"] is True
    assert fields["text"]["searchable"] is True


def test_add_chunks(monkeypatch, search_env):
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["body"] = json
        return FakeResp(200, {"value": [{"status": True}]})
    monkeypatch.setattr(httpx, "post", fake_post)
    store = AzureSearchVectorStore()
    store.add_chunks([{"id": "c1", "document_id": "d1", "knowledge_base_id": "kb1",
                       "workspace_id": "ws1", "text": "hello", "embedding": [0.1, 0.2],
                       "page_number": 2}])
    doc = seen["body"]["value"][0]
    assert doc["@search.action"] == "mergeOrUpload"
    assert doc["workspace_id"] == "ws1" and doc["page_number"] == 2
    assert doc["embedding"] == [0.1, 0.2]


def test_search_hybrid_tenant_filter_and_pagination(monkeypatch, search_env):
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["body"] = json
        return FakeResp(200, {"value": [{"id": "c1", "document_id": "d1", "text": "hello",
                                         "@search.score": 0.9, "page_number": 1}]})
    monkeypatch.setattr(httpx, "post", fake_post)
    store = AzureSearchVectorStore()
    out = store.search([0.1, 0.2], top_k=5, query_text="hello",
                       filters={"workspace_id": "ws1", "knowledge_base_id": "kb1",
                                "document_id": "d1"}, skip=10)
    body = seen["body"]
    # Tenant filter MUST be present in the request body (server-side enforced).
    assert body["filter"] == ("workspace_id eq 'ws1' and knowledge_base_id eq 'kb1' "
                              "and document_id eq 'd1'")
    assert body["search"] == "hello"
    assert body["vectorQueries"][0]["vector"] == [0.1, 0.2]
    assert body["top"] == 5 and body["skip"] == 10
    assert out[0]["chunk_id"] == "c1" and out[0]["score"] == 0.9


def test_search_dense_only_no_text(monkeypatch, search_env):
    seen = {}
    monkeypatch.setattr(httpx, "post",
                        lambda *a, **k: (seen.update(body=k["json"]), FakeResp(200, {"value": []}))[1])
    AzureSearchVectorStore().search([0.1], top_k=3)
    assert seen["body"]["search"] == "*"
    assert "filter" not in seen["body"]


def test_delete_document_uses_filter_scoped_search(monkeypatch, search_env):
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, json))
        if "docs/search" in url:
            assert json["filter"] == "document_id eq 'd1'"
            return FakeResp(200, {"value": [{"id": "c1"}, {"id": "c2"}]})
        return FakeResp(200, {"value": []})
    monkeypatch.setattr(httpx, "post", fake_post)
    AzureSearchVectorStore().delete_document("d1")
    assert len(calls) == 2
    delete_body = calls[1][1]
    assert delete_body["value"] == [{"@search.action": "delete", "id": "c1"},
                                    {"@search.action": "delete", "id": "c2"}]


def test_vector_store_selector(monkeypatch, search_env):
    monkeypatch.setenv("VECTOR_STORE", "azure_search")
    get_settings.cache_clear()
    try:
        assert isinstance(get_vector_store(), AzureSearchVectorStore)
    finally:
        monkeypatch.delenv("VECTOR_STORE", raising=False)
        get_settings.cache_clear()
    monkeypatch.setenv("VECTOR_STORE", "pgvector")
    get_settings.cache_clear()
    try:
        with pytest.raises(ProviderNotConfigured):
            get_vector_store()  # pgvector needs a session
    finally:
        monkeypatch.delenv("VECTOR_STORE", raising=False)
        get_settings.cache_clear()
    assert get_vector_store().__class__.__name__ == "InMemoryVectorStore"
