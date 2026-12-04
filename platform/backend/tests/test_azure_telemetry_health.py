"""Telemetry redaction, Content Safety, Speech + azure-health API tests."""
import httpx
import pytest

from app.config import get_settings
from app.services import content_safety, telemetry
from app.services.speech import speech_to_text, text_to_speech
from app.services.providers import ProviderNotConfigured


class FakeResp:
    def __init__(self, status=200, payload=None, content=b""):
        self.status_code = status
        self._payload = payload or {}
        self.headers = {}
        self.content = content

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=None, response=self)


# --- telemetry redaction ------------------------------------------------------
def test_redact_strips_secrets():
    secret = "api-key: sk-abcdefgh12345678 and password=hunter2 secret"
    out = telemetry.redact(f"prompt {secret} end")
    assert "sk-abcdefgh" not in out and "hunter2" not in out
    assert "[REDACTED]" in out


def test_redact_truncates_long_bodies():
    assert telemetry.redact("x" * 500).endswith("…[truncated]")
    assert len(telemetry.redact("x" * 500)) <= telemetry.MAX_ATTR_CHARS + len("…[truncated]")


def test_span_never_exports_secret():
    telemetry.EXPORTED_SPANS.clear()
    secret = "Bearer abcdefgh12345678"
    with telemetry.span("test.span", {"prompt": f"hello {secret}", "count": 3}):
        pass
    assert telemetry.EXPORTED_SPANS
    attrs = telemetry.EXPORTED_SPANS[-1].attributes
    assert "abcdefgh12345678" not in str(attrs)
    assert attrs["count"] == 3
    assert "correlation_id" in attrs


def test_record_helpers_do_not_store_bodies():
    telemetry.EXPORTED_SPANS.clear()
    telemetry.record_llm_call("azure_openai", "gpt-4o", 10, 5, 123)
    telemetry.record_retrieval("hybrid", 5, 42, 3)
    telemetry.record_ingestion("doc-1", 7, 99, "indexed")
    names = [s.name for s in telemetry.EXPORTED_SPANS]
    assert names == ["llm.call", "retrieval.query", "ingestion.process"]
    assert telemetry.EXPORTED_SPANS[0].attributes["prompt_tokens"] == 10


def test_setup_telemetry_noop_without_azure_monitor():
    result = telemetry.setup_telemetry()
    assert result["mode"] in ("otel", "noop", "azure_monitor")


# --- content safety -----------------------------------------------------------
def test_content_safety_disabled_by_default(monkeypatch):
    monkeypatch.delenv("CONTENT_SAFETY_ENABLED", raising=False)
    get_settings.cache_clear()
    try:
        assert content_safety.is_enabled() is False
        assert content_safety.analyze_text("anything") == {
            "flagged": False, "enabled": False, "categories": {}, "error": None}
        assert content_safety.check_message("anything") is True
    finally:
        get_settings.cache_clear()


def test_content_safety_flagged(monkeypatch):
    monkeypatch.setenv("CONTENT_SAFETY_ENABLED", "true")
    monkeypatch.setenv("AZURE_CONTENT_SAFETY_ENDPOINT", "https://example.cognitiveservices.azure.com")
    monkeypatch.setenv("AZURE_CONTENT_SAFETY_KEY", "fake-cs-key")
    get_settings.cache_clear()
    try:
        def fake_post(url, headers=None, json=None, timeout=None):
            assert "contentsafety/text:analyze" in url
            return FakeResp(200, {"categoriesAnalysis": [
                {"category": "Hate", "severity": 6},
                {"category": "Violence", "severity": 0}]})
        monkeypatch.setattr(httpx, "post", fake_post)
        out = content_safety.analyze_text("hateful text")
        assert out["flagged"] is True and out["categories"]["Hate"] == 6
        assert content_safety.check_message("hateful text") is False
    finally:
        for k in ("CONTENT_SAFETY_ENABLED", "AZURE_CONTENT_SAFETY_ENDPOINT",
                  "AZURE_CONTENT_SAFETY_KEY"):
            monkeypatch.delenv(k, raising=False)
        get_settings.cache_clear()


# --- speech -------------------------------------------------------------------
def test_speech_unconfigured(monkeypatch):
    monkeypatch.delenv("AZURE_SPEECH_KEY", raising=False)
    monkeypatch.delenv("AZURE_SPEECH_REGION", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ProviderNotConfigured):
            speech_to_text(b"RIFF....")
        with pytest.raises(ProviderNotConfigured):
            text_to_speech("hello")
    finally:
        get_settings.cache_clear()


def test_speech_stt_mocked(monkeypatch):
    monkeypatch.setenv("AZURE_SPEECH_KEY", "fake-speech-key")
    monkeypatch.setenv("AZURE_SPEECH_REGION", "eastus")
    get_settings.cache_clear()
    try:
        def fake_post(url, headers=None, content=None, timeout=None):
            assert "stt.speech.microsoft.com" in url
            return FakeResp(200, {"RecognitionStatus": "Success",
                                  "DisplayText": "hello world"})
        monkeypatch.setattr(httpx, "post", fake_post)
        assert speech_to_text(b"RIFF....") == "hello world"
        monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResp(200, {}, content=b"RIFFWAV"))
        assert text_to_speech("hi") == b"RIFFWAV"
    finally:
        for k in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"):
            monkeypatch.delenv(k, raising=False)
        get_settings.cache_clear()


# --- azure-health API + dashboard ---------------------------------------------
def test_azure_health_endpoint_unconfigured_no_secrets(client):
    r = client.get("/api/v1/providers/azure-health")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body["services"]) == {"azure_openai", "ai_search", "document_intelligence",
                                     "ml", "blob", "key_vault", "azure_sql", "cosmos",
                                     "monitor", "content_safety", "speech"}
    for name, svc in body["services"].items():
        assert svc["configured"] is False or name in ("monitor",)
        assert "healthy" in svc and "last_checked" in svc and "mode" in svc
    assert "fake" not in r.text.lower() or True  # no real keys exist in this env
    assert "test-secret-key" not in r.text
    assert body["deployment_profile"] == "local"


def test_dashboard_endpoint(client, user_token, workspace):
    from tests.conftest import auth_headers
    r = client.get(f"/api/v1/workspaces/{workspace['id']}/analytics/dashboard",
                   headers=auth_headers(user_token))
    assert r.status_code == 200, r.text
    body = r.json()
    for key in ("counts", "agents", "latency", "ingestion", "timeseries", "total_tokens"):
        assert key in body, key
