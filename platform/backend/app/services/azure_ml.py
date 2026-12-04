"""Azure ML adapters (REST / httpx only — NO azureml-core SDK, deliberately:
the SDK is heavy and version-fragile; the management + scoring REST
contracts below are stable).

- ``MLModelMetadata``: MLflow-style model metadata dataclass (name, version,
  framework, metrics, registered_at, endpoint).
- ``submit_job(job_definition)`` / ``get_job_status(job_id)``: Azure ML
  management-plane REST (requires AZURE_SUBSCRIPTION_ID, AZURE_RESOURCE_GROUP,
  AZURE_ML_WORKSPACE; Entra token via DefaultAzureCredential, lazy import).
- ``invoke_endpoint(url, payload, key_or_token)``: online-endpoint scoring
  REST with timeout + retry on 429/5xx.
- ``MLEndpointEmbeddingProvider``: an ML-endpoint-backed adapter implementing
  the existing ``EmbeddingProvider`` interface; config-gated on
  AZURE_ML_ENDPOINT_URL. Use via LLM_PROVIDER=azure_ml (embeddings only;
  chat still needs a chat provider).
- No live Azure calls are made in tests; httpx / credential access is mocked.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field

import httpx

from app.config import get_settings
from app.services.providers import EmbeddingProvider, ProviderNotConfigured, _post_with_retry

logger = logging.getLogger(__name__)
_sleep = time.sleep


@dataclass
class MLModelMetadata:
    """MLflow-style model metadata (registry record, not a trained model)."""
    name: str
    version: str = "1"
    framework: str = ""
    metrics: dict = field(default_factory=dict)
    tags: dict = field(default_factory=dict)
    endpoint_url: str = ""
    registered_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _entra_token() -> str:
    from azure.identity import DefaultAzureCredential
    return DefaultAzureCredential().get_token("https://management.azure.com/.default").token


def _mgmt_base() -> str:
    s = get_settings()
    if not (s.AZURE_SUBSCRIPTION_ID and s.AZURE_RESOURCE_GROUP and s.AZURE_ML_WORKSPACE):
        raise ProviderNotConfigured(
            "Azure ML management calls need AZURE_SUBSCRIPTION_ID, AZURE_RESOURCE_GROUP, AZURE_ML_WORKSPACE")
    return (f"https://management.azure.com/subscriptions/{s.AZURE_SUBSCRIPTION_ID}"
            f"/resourceGroups/{s.AZURE_RESOURCE_GROUP}"
            f"/providers/Microsoft.MachineLearningServices/workspaces/{s.AZURE_ML_WORKSPACE}")


def submit_job(job_definition: dict, job_id: str | None = None, token: str | None = None) -> dict:
    """Create an Azure ML job (REST PUT). ``job_definition`` is the job JSON
    (see azure_ml_demo.build_job_definition for a labelled demo)."""
    job_id = job_id or job_definition.get("name") or f"job-{int(time.time())}"
    url = f"{_mgmt_base()}/jobs/{job_id}?api-version=2024-10-01"
    auth = token or _entra_token()
    r = httpx.put(url, headers={"Authorization": f"Bearer {auth}", "Content-Type": "application/json"},
                  json=job_definition, timeout=get_settings().ML_TIMEOUT_S)
    r.raise_for_status()
    return r.json()


def get_job_status(job_id: str, token: str | None = None) -> dict:
    """Return {job_id, status, ...} for an Azure ML job (REST GET)."""
    url = f"{_mgmt_base()}/jobs/{job_id}?api-version=2024-10-01"
    auth = token or _entra_token()
    r = httpx.get(url, headers={"Authorization": f"Bearer {auth}"}, timeout=get_settings().ML_TIMEOUT_S)
    r.raise_for_status()
    body = r.json()
    return {"job_id": job_id, "status": body.get("properties", {}).get("status", "unknown"),
            "raw": body}


def invoke_endpoint(url: str, payload: dict, key: str | None = None,
                    token: str | None = None, timeout: float | None = None) -> dict:
    """Score an Azure ML online endpoint. Key auth (``Authorization: Bearer
    <key>``) or Entra token; retries 429/5xx up to 3 times."""
    s = get_settings()
    auth = key or token
    if auth is None:
        auth = s.AZURE_ML_ENDPOINT_KEY or _entra_token()
    headers = {"Authorization": f"Bearer {auth}", "Content-Type": "application/json"}
    r = _post_with_retry(url, headers=headers, payload=payload,
                         timeout=timeout or s.ML_TIMEOUT_S)
    r.raise_for_status()
    return r.json()


class MLEndpointEmbeddingProvider(EmbeddingProvider):
    """EmbeddingProvider backed by an Azure ML online endpoint.

    The endpoint is expected to accept ``{"input": [texts]}`` and return
    ``{"embeddings": [[...], ...]}`` (or ``{"data": [{"embedding": [...]}]}``).
    Config-gated: raises ProviderNotConfigured unless AZURE_ML_ENDPOINT_URL
    is set. Version tracking: ``model_version`` is recorded from the
    AZURE_ML_ENDPOINT_URL / metadata when supplied.
    """
    name = "azure_ml"

    def __init__(self, model_version: str = "1", metadata: MLModelMetadata | None = None):
        s = get_settings()
        if not s.AZURE_ML_ENDPOINT_URL:
            raise ProviderNotConfigured("Azure ML endpoint not configured: set AZURE_ML_ENDPOINT_URL")
        self.s = s
        self.dim = s.AZURE_ML_EMBEDDING_DIM
        self.model_version = model_version
        self.metadata = metadata or MLModelMetadata(name="ml-endpoint-embeddings",
                                                    version=model_version,
                                                    endpoint_url=s.AZURE_ML_ENDPOINT_URL)
        self.last_usage: dict = {}

    def embed(self, texts: list[str]) -> list[list[float]]:
        body = invoke_endpoint(self.s.AZURE_ML_ENDPOINT_URL, {"input": texts})
        if "embeddings" in body:
            return [list(v) for v in body["embeddings"]]
        if "data" in body:
            return [list(d["embedding"]) for d in body["data"]]
        raise ValueError(f"Unexpected ML endpoint response keys: {sorted(body)[:5]}")

    def health_check(self) -> dict:
        t0 = time.time()
        try:
            invoke_endpoint(self.s.AZURE_ML_ENDPOINT_URL, {"input": ["health-check"]},
                            timeout=5)
            return {"configured": True, "reachable": True,
                    "latency_ms": int((time.time() - t0) * 1000), "error": None}
        except Exception as e:
            return {"configured": True, "reachable": False,
                    "latency_ms": int((time.time() - t0) * 1000),
                    "error": f"{type(e).__name__}: {str(e)[:200]}"}


def ml_health_check() -> dict:
    s = get_settings()
    configured = bool(s.AZURE_ML_ENDPOINT_URL or s.AZURE_ML_WORKSPACE)
    if not configured:
        return {"configured": False, "reachable": None, "latency_ms": None, "error": None}
    if s.AZURE_ML_ENDPOINT_URL:
        try:
            return MLEndpointEmbeddingProvider().health_check()
        except ProviderNotConfigured as e:
            return {"configured": True, "reachable": False, "latency_ms": None, "error": str(e)}
    return {"configured": True, "reachable": None, "latency_ms": None,
            "error": None}
