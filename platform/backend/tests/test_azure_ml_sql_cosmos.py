"""Azure ML, Azure SQL, Cosmos adapter + ML demo tests (mocked only)."""
import httpx
import pytest
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.services import azure_ml
from app.services.azure_ml import (
    MLEndpointEmbeddingProvider, MLModelMetadata, get_job_status, invoke_endpoint,
    submit_job)
from app.services.azure_ml_demo import (
    baseline_accuracy, build_job_definition, load_dataset)
from app.services.azure_sql import AUDIT_LOG, AzureSQLDataSource
from app.services.cosmos import CosmosAdapter
from app.services.providers import ProviderNotConfigured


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
def ml_env(monkeypatch):
    monkeypatch.setenv("AZURE_ML_ENDPOINT_URL", "https://example.ml.azure.com/score")
    monkeypatch.setenv("AZURE_ML_ENDPOINT_KEY", "fake-ml-key")
    monkeypatch.setenv("AZURE_SUBSCRIPTION_ID", "sub-1")
    monkeypatch.setenv("AZURE_RESOURCE_GROUP", "rg-1")
    monkeypatch.setenv("AZURE_ML_WORKSPACE", "ws-ml")
    monkeypatch.setattr(azure_ml, "_entra_token", lambda: "fake-token")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_ml_invoke_endpoint(monkeypatch, ml_env):
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, payload=json)
        return FakeResp(200, {"embeddings": [[0.1, 0.2, 0.3]]})
    monkeypatch.setattr(httpx, "post", fake_post)
    out = invoke_endpoint("https://example.ml.azure.com/score", {"input": ["hi"]})
    assert out["embeddings"] == [[0.1, 0.2, 0.3]]
    assert seen["headers"]["Authorization"] == "Bearer fake-ml-key"
    assert MLEndpointEmbeddingProvider().embed(["hi"]) == [[0.1, 0.2, 0.3]]


def test_ml_endpoint_unconfigured(monkeypatch):
    monkeypatch.delenv("AZURE_ML_ENDPOINT_URL", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ProviderNotConfigured):
            MLEndpointEmbeddingProvider()
    finally:
        get_settings.cache_clear()


def test_ml_job_submit_and_status(monkeypatch, ml_env):
    seen = {}
    monkeypatch.setattr(httpx, "put", lambda url, headers=None, json=None, timeout=None:
                        (seen.update(url=url, body=json), FakeResp(200, {"name": "job-1"}))[1])
    monkeypatch.setattr(httpx, "get", lambda url, headers=None, timeout=None:
                        FakeResp(200, {"properties": {"status": "Completed"}}))
    job = build_job_definition()
    out = submit_job(job, job_id="job-1")
    assert out["name"] == "job-1"
    assert "sub-1" in seen["url"] and "ws-ml" in seen["url"]
    status = get_job_status("job-1")
    assert status["status"] == "Completed" and status["job_id"] == "job-1"


def test_ml_model_metadata():
    m = MLModelMetadata(name="demo", version="2", framework="sklearn",
                        metrics={"accuracy": 0.9})
    d = m.to_dict()
    assert d["name"] == "demo" and d["metrics"]["accuracy"] == 0.9


def test_ml_demo_dataset():
    rows = load_dataset()
    assert len(rows) == 20
    assert all(set(r) == {"f1", "f2", "f3", "f4", "label"} for r in rows)
    base = baseline_accuracy(rows)
    assert base["n"] == 20
    assert base["rule_accuracy_f1_plus_f2_gt_1"] == 1.0  # generative rule
    assert 0.5 <= base["majority_accuracy"] <= 1.0
    job = build_job_definition()
    assert job["properties"]["jobType"] == "Command"
    assert job["properties"]["tags"]["demo"] == "true"


# --- Azure SQL ---------------------------------------------------------------
@pytest.fixture
def sqlite_engine():
    eng = create_engine("sqlite://")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE docs (id TEXT, title TEXT)"))
        conn.execute(text("INSERT INTO docs VALUES ('1', 'hello'), ('2', 'world')"))
    return eng


def test_azure_sql_readonly_rejection(sqlite_engine):
    ds = AzureSQLDataSource(engine=sqlite_engine, allowed_tables={"docs"})
    for bad in ("DELETE FROM docs", "INSERT INTO docs VALUES ('3','x')",
                "UPDATE docs SET title='x'", "DROP TABLE docs",
                "SELECT * FROM docs; SELECT * FROM docs",
                "SELECT * FROM other_table", "SELECT * FROM docs -- comment"):
        with pytest.raises(ValueError):
            ds.query(bad)


def test_azure_sql_select_and_audit(sqlite_engine):
    AUDIT_LOG.clear()
    ds = AzureSQLDataSource(engine=sqlite_engine, allowed_tables={"docs"})
    out = ds.query("SELECT id, title FROM docs")
    assert out["row_count"] == 2 and out["columns"] == ["id", "title"]
    assert out["rows"][0]["title"] == "hello"
    assert len(AUDIT_LOG) == 1 and AUDIT_LOG[0]["row_count"] == 2
    assert "SELECT" in AUDIT_LOG[0]["sql"]
    assert ds.health_check()["reachable"] is True


def test_azure_sql_unconfigured(monkeypatch):
    monkeypatch.delenv("AZURE_SQL_CONNECTION_STRING", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ProviderNotConfigured):
            AzureSQLDataSource()
    finally:
        get_settings.cache_clear()


# --- Cosmos ------------------------------------------------------------------
class FakeCosmosContainer:
    def __init__(self):
        self.items = {}

    def create_item(self, body):
        self.items[body["id"]] = body
        return body

    def read_item(self, item, partition_key):
        if item not in self.items:
            raise KeyError(item)
        return self.items[item]

    def query_items(self, query, parameters=None, enable_cross_partition_query=False):
        ws = parameters[0]["value"] if parameters else None
        return [i for i in self.items.values()
                if i.get("workspace_id") == ws and i.get("type") == "conversation_metadata"]


def test_cosmos_adapter_mocked(monkeypatch):
    monkeypatch.setenv("AZURE_COSMOSDB_ENDPOINT", "https://example.documents.azure.com")
    monkeypatch.setenv("AZURE_COSMOSDB_KEY", "fake-key")
    monkeypatch.setenv("AZURE_COSMOSDB_NAME", "db")
    monkeypatch.setenv("AZURE_COSMOSDB_CONTAINER_NAME", "c")
    get_settings.cache_clear()
    try:
        fake = FakeCosmosContainer()
        ad = CosmosAdapter(container=fake)
        ad.put_checkpoint("t1", "ws1", {"state": "x"})
        assert ad.get_checkpoint("t1", "ws1") == {"state": "x"}
        assert ad.get_checkpoint("missing", "ws1") is None
        ad.save_conversation_metadata("conv1", "ws1", {"title": "Hi"})
        assert len(ad.list_conversations("ws1")) == 1
        assert ad.list_conversations("other") == []
        assert ad.health_check()["reachable"] is True
    finally:
        for k in ("AZURE_COSMOSDB_ENDPOINT", "AZURE_COSMOSDB_KEY",
                  "AZURE_COSMOSDB_NAME", "AZURE_COSMOSDB_CONTAINER_NAME"):
            monkeypatch.delenv(k, raising=False)
        get_settings.cache_clear()


def test_cosmos_unconfigured(monkeypatch):
    for k in ("AZURE_COSMOSDB_ENDPOINT", "AZURE_COSMOSDB_KEY",
              "AZURE_COSMOSDB_NAME", "AZURE_COSMOSDB_CONTAINER_NAME"):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ProviderNotConfigured):
            CosmosAdapter()
    finally:
        get_settings.cache_clear()
