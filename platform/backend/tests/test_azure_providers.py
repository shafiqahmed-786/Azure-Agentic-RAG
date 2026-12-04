"""Azure OpenAI provider tests (mocked httpx only — no live Azure calls)."""
import json

import httpx
import pytest

from app.config import get_settings
from app.services import providers as prov
from app.services.providers import (
    AzureEmbeddingProvider, AzureOpenAIProvider, MockProvider, ProviderNotConfigured)


class FakeResp:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=None, response=self)


@pytest.fixture
def azure_env(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "fake-key")
    monkeypatch.setenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "gpt-4o")
    monkeypatch.setenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-small")
    monkeypatch.setenv("AZURE_OPENAI_API_VERSION", "2024-10-21")
    monkeypatch.setenv("LLM_PROVIDER", "azure_openai")
    monkeypatch.setattr(prov, "_sleep", lambda s: None)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _chat_payload(content="hello", usage=None):
    return {"choices": [{"message": {"content": content}}],
            "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}


def test_unconfigured_raises(monkeypatch):
    monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ProviderNotConfigured):
            AzureOpenAIProvider()
    finally:
        get_settings.cache_clear()


def test_chat_complete_usage_cost(monkeypatch, azure_env):
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, payload=json)
        return FakeResp(200, _chat_payload())
    monkeypatch.setattr(httpx, "post", fake_post)
    p = AzureOpenAIProvider()
    text, usage, cost = p.complete_with_usage([{"role": "user", "content": "hi"}])
    assert text == "hello"
    assert usage["total_tokens"] == 15
    assert cost == pytest.approx((10 / 1000) * 0.005 + (5 / 1000) * 0.015)
    assert "2024-10-21" in seen["url"]
    assert "gpt-4o" in seen["url"]
    assert seen["headers"]["api-key"] == "fake-key"
    assert p.complete([{"role": "user", "content": "hi"}]) == "hello"


def test_retry_on_429_then_success(monkeypatch, azure_env):
    calls = {"n": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["n"] += 1
        if calls["n"] < 3:
            return FakeResp(429, {}, headers={"Retry-After": "0"})
        return FakeResp(200, _chat_payload())
    monkeypatch.setattr(httpx, "post", fake_post)
    assert AzureOpenAIProvider().complete([{"role": "user", "content": "hi"}]) == "hello"
    assert calls["n"] == 3


def test_retry_exhausted_raises(monkeypatch, azure_env):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResp(500, {}))
    with pytest.raises(httpx.HTTPStatusError):
        AzureOpenAIProvider().complete([{"role": "user", "content": "hi"}])


def test_structured_output_and_tools_passthrough(monkeypatch, azure_env):
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["payload"] = json
        return FakeResp(200, _chat_payload('{"a": 1}'))
    monkeypatch.setattr(httpx, "post", fake_post)
    tools = [{"type": "function", "function": {"name": "get_weather"}}]
    AzureOpenAIProvider().complete(
        [{"role": "user", "content": "hi"}],
        response_format={"type": "json_object"}, tools=tools, tool_choice="auto")
    assert seen["payload"]["response_format"] == {"type": "json_object"}
    assert seen["payload"]["tools"] == tools
    assert seen["payload"]["tool_choice"] == "auto"


def test_stream_sse(monkeypatch, azure_env):
    class FakeStream:
        def __init__(self, *a, **k):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def raise_for_status(self):
            return None
        def iter_lines(self):
            yield 'data: {"choices": [{"delta": {"content": "hel"}}]}'
            yield 'data: {"choices": [{"delta": {"content": "lo"}}]}'
            yield 'data: [DONE]'
    monkeypatch.setattr(httpx, "stream", FakeStream)
    assert "".join(AzureOpenAIProvider().stream([{"role": "user", "content": "hi"}])) == "hello"


def test_embeddings_usage(monkeypatch, azure_env):
    def fake_post(url, headers=None, json=None, timeout=None):
        assert "text-embedding-3-small" in url
        return FakeResp(200, {"data": [{"embedding": [0.1, 0.2]}],
                              "usage": {"prompt_tokens": 4, "total_tokens": 4}})
    monkeypatch.setattr(httpx, "post", fake_post)
    vecs, usage, cost = AzureEmbeddingProvider().embed_with_usage(["hello"])
    assert vecs == [[0.1, 0.2]]
    assert usage["total_tokens"] == 4
    assert cost >= 0


def test_provider_contract_mock_vs_azure(monkeypatch, azure_env):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResp(200, _chat_payload()))

    class FakeStream:
        def __init__(self, *a, **k):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def raise_for_status(self):
            return None
        def iter_lines(self):
            yield 'data: {"choices": [{"delta": {"content": "ok"}}]}'
            yield 'data: [DONE]'
    monkeypatch.setattr(httpx, "stream", FakeStream)
    for provider in (MockProvider(), AzureOpenAIProvider()):
        assert isinstance(provider.complete([{"role": "user", "content": "x"}]), str)
        assert list(provider.stream([{"role": "user", "content": "x"}]))
        text, usage, cost = provider.complete_with_usage([{"role": "user", "content": "x"}])
        assert isinstance(text, str) and isinstance(usage, dict) and cost >= 0
        assert isinstance(provider.health_check(), dict)
    assert isinstance(MockProvider().embed(["x"])[0], list)


def test_health_check_unreachable(monkeypatch, azure_env):
    def boom(*a, **k):
        raise httpx.ConnectError("nope", request=None)
    monkeypatch.setattr(httpx, "get", boom)
    h = AzureOpenAIProvider().health_check()
    assert h["configured"] is True and h["reachable"] is False
    assert "fake-key" not in json.dumps(h)
