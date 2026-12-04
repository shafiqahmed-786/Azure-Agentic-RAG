"""LLM / embedding providers. Mock is deterministic and labelled mock/test-only.

Azure OpenAI is implemented over httpx REST (the existing pattern), NOT the
``openai`` SDK: the SDK's major-version API surface has moved several times
(openai 3.x vs 1.x), while the Azure REST contract (``/openai/deployments/…``)
is stable and already used by V1. Keeping REST avoids a new SDK version risk
and keeps every request mockable with a plain ``httpx.post`` monkeypatch.

Features added in V2: streaming (SSE), embeddings usage, structured outputs
(``response_format``) + tool/function calling passthrough, separate chat /
embedding deployments, configurable api-version, retry + exponential backoff
on 429/5xx (max 3), token usage + estimated cost, per-service timeouts, and
``health_check()``. No live Azure calls are made in tests — httpx is mocked.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import time
from abc import ABC, abstractmethod

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

# Module-level sleep indirection so tests can monkeypatch it without touching
# the global ``time`` module.
_sleep = time.sleep


class ProviderNotConfigured(Exception):
    pass


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def complete(self, messages: list[dict], **kwargs) -> str: ...

    def stream(self, messages: list[dict], **kwargs):
        yield self.complete(messages, **kwargs)

    def complete_with_usage(self, messages: list[dict], **kwargs) -> tuple[str, dict, float]:
        """Return (text, usage dict, estimated USD cost). Default: no usage."""
        return self.complete(messages, **kwargs), {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, 0.0

    def health_check(self) -> dict:
        return {"configured": True, "reachable": None, "latency_ms": None, "error": None}


class EmbeddingProvider(ABC):
    name: str = "base"
    dim: int = 128

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def embed_with_usage(self, texts: list[str]) -> tuple[list[list[float]], dict, float]:
        return self.embed(texts), {"prompt_tokens": 0, "total_tokens": 0}, 0.0

    def health_check(self) -> dict:
        return {"configured": True, "reachable": None, "latency_ms": None, "error": None}


def _hash_embedding(text: str, dim: int = 128) -> list[float]:
    vec = [0.0] * dim
    for tok in text.lower().split():
        h = int(hashlib.sha256(tok.encode()).hexdigest(), 16)
        vec[h % dim] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _is_retryable(status: int) -> bool:
    return status == 429 or status >= 500


def _post_with_retry(url: str, *, headers: dict, payload: dict, timeout: float,
                     max_retries: int = 3, _client_post=None) -> httpx.Response:
    """POST with exponential backoff on 429/5xx. ``_client_post`` is an
    injectable (defaults to httpx.post) so tests can stub transport."""
    post = _client_post or httpx.post
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            r = post(url, headers=headers, json=payload, timeout=timeout)
        except httpx.RequestError as e:
            last_exc = e
            if attempt < max_retries:
                _sleep(0.1 * (2 ** attempt))
                continue
            raise
        if _is_retryable(r.status_code) and attempt < max_retries:
            retry_after = r.headers.get("Retry-After")
            delay = float(retry_after) if retry_after else 0.1 * (2 ** attempt)
            _sleep(min(delay, 5.0))
            continue
        return r
    raise last_exc  # pragma: no cover - defensive


def estimate_cost(usage: dict, *, input_rate: float | None = None,
                  output_rate: float | None = None) -> float:
    """Estimated USD cost from a usage dict, using config COST_PER_1K_* rates
    (labelled estimates only)."""
    s = get_settings()
    inp = input_rate if input_rate is not None else s.COST_PER_1K_INPUT
    out = output_rate if output_rate is not None else s.COST_PER_1K_OUTPUT
    return (usage.get("prompt_tokens", 0) / 1000.0) * inp + (usage.get("completion_tokens", 0) / 1000.0) * out


def _safe_error(exc: Exception) -> str:
    """Error string safe to return in health payloads (no keys / bodies)."""
    return f"{type(exc).__name__}: {str(exc)[:200]}"


class MockProvider(LLMProvider, EmbeddingProvider):
    """Deterministic mock/test-only provider. Never used as a real LLM."""
    name = "mock"

    def complete(self, messages: list[dict], **kwargs) -> str:
        last = messages[-1].get("content", "") if messages else ""
        return f"[mock] Answer based on the retrieved context for: {last}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [_hash_embedding(t) for t in texts]

    def health_check(self) -> dict:
        return {"configured": True, "reachable": True, "latency_ms": 0, "error": None}


def _env_or_vault(env_name: str, vault_name: str) -> str:
    """Env first; Key Vault only as fallback when env is empty. Never raises."""
    import os
    val = os.environ.get(env_name, "")
    if val:
        return val
    try:
        from app.services.keyvault import get_secret
        return get_secret(vault_name) or ""
    except Exception:
        return ""


class AzureOpenAIProvider(LLMProvider):
    name = "azure_openai"
    max_retries = 3

    def __init__(self):
        s = get_settings()
        api_key = s.AZURE_OPENAI_API_KEY or _env_or_vault("AZURE_OPENAI_API_KEY", "azure-openai-api-key")
        if not s.AZURE_OPENAI_ENDPOINT or not api_key or not s.AZURE_OPENAI_CHAT_DEPLOYMENT:
            raise ProviderNotConfigured("Azure OpenAI not configured: set AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, AZURE_OPENAI_CHAT_DEPLOYMENT")
        self.s = s
        self.api_key = api_key
        self.last_usage: dict = {}
        self.last_cost_usd: float = 0.0

    def _url(self, deployment: str, kind: str) -> str:
        return (f"{self.s.AZURE_OPENAI_ENDPOINT.rstrip('/')}/openai/deployments/"
                f"{deployment}/{kind}?api-version={self.s.AZURE_OPENAI_API_VERSION}")

    def _headers(self) -> dict:
        return {"api-key": self.api_key, "Content-Type": "application/json"}

    def _build_payload(self, messages: list[dict], **kwargs) -> dict:
        payload: dict = {"messages": messages, "temperature": kwargs.pop("temperature", 0)}
        # Structured outputs + tool/function calling are passed through verbatim.
        for key in ("response_format", "tools", "tool_choice", "max_tokens", "top_p", "seed", "stop"):
            if key in kwargs:
                payload[key] = kwargs.pop(key)
        payload.update(kwargs)
        return payload

    def complete(self, messages: list[dict], **kwargs) -> str:
        text, _, _ = self.complete_with_usage(messages, **kwargs)
        return text

    def complete_with_usage(self, messages: list[dict], **kwargs) -> tuple[str, dict, float]:
        from app.services import telemetry
        t0 = time.time()
        payload = self._build_payload(messages, **kwargs)
        r = _post_with_retry(self._url(self.s.AZURE_OPENAI_CHAT_DEPLOYMENT, "chat/completions"),
                             headers=self._headers(), payload=payload, timeout=self.s.LLM_TIMEOUT_S)
        r.raise_for_status()
        body = r.json()
        text = body["choices"][0]["message"]["content"] or ""
        usage = body.get("usage") or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        cost = estimate_cost(usage)
        self.last_usage, self.last_cost_usd = usage, cost
        try:
            telemetry.record_llm_call("azure_openai", self.s.AZURE_OPENAI_CHAT_DEPLOYMENT,
                                      usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0),
                                      int((time.time() - t0) * 1000))
        except Exception:
            pass
        return text, usage, cost

    def stream(self, messages: list[dict], **kwargs):
        """Yield content deltas from the SSE chat-completions stream."""
        payload = self._build_payload(messages, **kwargs)
        payload["stream"] = True
        url = self._url(self.s.AZURE_OPENAI_CHAT_DEPLOYMENT, "chat/completions")
        with httpx.stream("POST", url, headers=self._headers(), json=payload,
                          timeout=self.s.LLM_TIMEOUT_S) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                delta = (chunk.get("choices") or [{}])[0].get("delta", {})
                if delta.get("content"):
                    yield delta["content"]
                usage = chunk.get("usage")
                if usage:
                    self.last_usage = usage
                    self.last_cost_usd = estimate_cost(usage)

    def health_check(self) -> dict:
        t0 = time.time()
        try:
            # Cheap probe: list deployments is not exposed; use a 1-token chat
            # call only when explicitly configured — here we do a HEAD-style
            # probe via embeddings with empty input is invalid, so probe the
            # endpoint root with a short timeout and treat any HTTP response
            # (even 404/401) as "reachable but misconfigured" — never a secret.
            r = httpx.get(self.s.AZURE_OPENAI_ENDPOINT.rstrip("/"), timeout=5)
            return {"configured": True, "reachable": True,
                    "latency_ms": int((time.time() - t0) * 1000),
                    "error": None if r.status_code < 500 else f"HTTP {r.status_code}"}
        except Exception as e:
            return {"configured": True, "reachable": False,
                    "latency_ms": int((time.time() - t0) * 1000), "error": _safe_error(e)}


class AzureEmbeddingProvider(EmbeddingProvider):
    name = "azure_openai"
    dim = 1536

    def __init__(self):
        s = get_settings()
        api_key = s.AZURE_OPENAI_API_KEY or _env_or_vault("AZURE_OPENAI_API_KEY", "azure-openai-api-key")
        if not s.AZURE_OPENAI_ENDPOINT or not api_key or not s.AZURE_OPENAI_EMBEDDING_DEPLOYMENT:
            raise ProviderNotConfigured("Azure OpenAI embeddings not configured")
        self.s = s
        self.api_key = api_key
        self.last_usage: dict = {}
        self.last_cost_usd: float = 0.0

    def embed(self, texts: list[str]) -> list[list[float]]:
        vecs, _, _ = self.embed_with_usage(texts)
        return vecs

    def embed_with_usage(self, texts: list[str]) -> tuple[list[list[float]], dict, float]:
        url = (f"{self.s.AZURE_OPENAI_ENDPOINT.rstrip('/')}/openai/deployments/"
               f"{self.s.AZURE_OPENAI_EMBEDDING_DEPLOYMENT}/embeddings"
               f"?api-version={self.s.AZURE_OPENAI_API_VERSION}")
        r = _post_with_retry(url, headers={"api-key": self.api_key, "Content-Type": "application/json"},
                             payload={"input": texts}, timeout=self.s.EMBEDDING_TIMEOUT_S)
        r.raise_for_status()
        body = r.json()
        usage = body.get("usage") or {"prompt_tokens": 0, "total_tokens": 0}
        cost = (usage.get("total_tokens", 0) / 1000.0) * self.s.COST_PER_1K_EMBEDDING
        self.last_usage, self.last_cost_usd = usage, cost
        return [d["embedding"] for d in body["data"]], usage, cost

    def health_check(self) -> dict:
        return {"configured": True, "reachable": None, "latency_ms": None,
                "error": None}  # reachability is covered by the chat provider probe


class OpenAICompatibleProvider(LLMProvider):
    name = "openai"

    def __init__(self):
        s = get_settings()
        if not s.OPENAI_API_KEY:
            raise ProviderNotConfigured("OpenAI not configured: set OPENAI_API_KEY")
        self.s = s

    def complete(self, messages: list[dict], **kwargs) -> str:
        base = (self.s.OPENAI_BASE_URL or "https://api.openai.com/v1").rstrip("/")
        model = self.s.CHAT_MODEL or "gpt-4o-mini"
        payload = {"model": model, "messages": messages, "temperature": 0}
        for key in ("response_format", "tools", "tool_choice", "max_tokens"):
            if key in kwargs:
                payload[key] = kwargs[key]
        r = _post_with_retry(f"{base}/chat/completions",
                             headers={"Authorization": f"Bearer {self.s.OPENAI_API_KEY}"},
                             payload=payload, timeout=self.s.LLM_TIMEOUT_S)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


class OpenAIEmbeddingProvider(EmbeddingProvider):
    name = "openai"
    dim = 1536

    def __init__(self):
        s = get_settings()
        if not s.OPENAI_API_KEY:
            raise ProviderNotConfigured("OpenAI embeddings not configured: set OPENAI_API_KEY")
        self.s = s

    def embed(self, texts: list[str]) -> list[list[float]]:
        base = (self.s.OPENAI_BASE_URL or "https://api.openai.com/v1").rstrip("/")
        model = self.s.EMBEDDING_MODEL or "text-embedding-3-small"
        r = _post_with_retry(f"{base}/embeddings", headers={"Authorization": f"Bearer {self.s.OPENAI_API_KEY}"},
                             payload={"model": model, "input": texts}, timeout=self.s.EMBEDDING_TIMEOUT_S)
        r.raise_for_status()
        return [d["embedding"] for d in r.json()["data"]]


class OllamaProvider(LLMProvider):
    name = "ollama"

    def complete(self, messages: list[dict], **kwargs) -> str:
        s = get_settings()
        model = s.CHAT_MODEL or "llama3.1"
        r = httpx.post(f"{s.OLLAMA_BASE_URL.rstrip('/')}/api/chat",
                       json={"model": model, "messages": messages, "stream": False}, timeout=120)
        r.raise_for_status()
        return r.json()["message"]["content"]


class OllamaEmbeddingProvider(EmbeddingProvider):
    name = "ollama"

    def embed(self, texts: list[str]) -> list[list[float]]:
        s = get_settings()
        model = s.EMBEDDING_MODEL or "nomic-embed-text"
        out = []
        for t in texts:
            r = httpx.post(f"{s.OLLAMA_BASE_URL.rstrip('/')}/api/embeddings", json={"model": model, "prompt": t}, timeout=60)
            r.raise_for_status()
            out.append(r.json()["embedding"])
        return out


def get_chat_provider() -> LLMProvider:
    provider = get_settings().LLM_PROVIDER.lower()
    if provider == "mock":
        return MockProvider()
    if provider == "azure_openai":
        return AzureOpenAIProvider()
    if provider == "openai":
        return OpenAICompatibleProvider()
    if provider == "ollama":
        return OllamaProvider()
    raise ProviderNotConfigured(f"Unknown LLM_PROVIDER={provider!r} (expected mock|azure_openai|openai|ollama)")


def get_embedding_provider() -> EmbeddingProvider:
    provider = get_settings().LLM_PROVIDER.lower()
    if provider == "mock":
        return MockProvider()
    if provider == "azure_openai":
        return AzureEmbeddingProvider()
    if provider == "openai":
        return OpenAIEmbeddingProvider()
    if provider == "ollama":
        return OllamaEmbeddingProvider()
    if provider == "azure_ml":
        from app.services.azure_ml import MLEndpointEmbeddingProvider
        return MLEndpointEmbeddingProvider()
    raise ProviderNotConfigured(f"Unknown LLM_PROVIDER={provider!r}")
