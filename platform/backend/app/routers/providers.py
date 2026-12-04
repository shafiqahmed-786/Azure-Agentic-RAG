"""Providers router: GET /providers (status, NO secrets), GET/PUT /settings.
PUT only updates an in-memory, session-only runtime override dict — it is
never persisted to env or disk, and that is stated in the response."""
from __future__ import annotations

from fastapi import APIRouter

from app.config import get_settings, runtime_overrides
from app.services.providers import ProviderNotConfigured, get_chat_provider, get_embedding_provider

router = APIRouter(prefix="/providers", tags=["providers"])


def _status(name: str, configured: bool, detail: str = "") -> dict:
    return {"provider": name, "configured": configured, "detail": detail}


@router.get("")
def list_providers():
    s = get_settings()
    out = []
    out.append(_status("mock", True, "Deterministic mock/test-only provider, always available"))
    try:
        get_chat_provider() if s.LLM_PROVIDER == "azure_openai" else None
        out.append(_status("azure_openai", bool(s.AZURE_OPENAI_ENDPOINT and s.AZURE_OPENAI_API_KEY),
                           "Configured" if s.AZURE_OPENAI_ENDPOINT and s.AZURE_OPENAI_API_KEY else "Missing Azure OpenAI endpoint / key / deployment"))
    except ProviderNotConfigured as e:
        out.append(_status("azure_openai", False, str(e)))
    out.append(_status("openai", bool(s.OPENAI_API_KEY), "Configured" if s.OPENAI_API_KEY else "Missing OpenAI API key"))
    out.append(_status("ollama", True, f"Base URL configured: {s.OLLAMA_BASE_URL} (reachability not checked here)"))
    out.append(_status("azure_search", bool(s.AZURE_SEARCH_ENDPOINT and s.AZURE_SEARCH_KEY),
                       "Configured" if s.AZURE_SEARCH_ENDPOINT and s.AZURE_SEARCH_KEY else "Missing Azure AI Search endpoint / key"))
    out.append(_status("tavily", bool(s.TAVILY_API_KEY), "Configured" if s.TAVILY_API_KEY else "Missing Tavily key (web research disabled)"))
    return {"active_provider": s.LLM_PROVIDER, "providers": out}


def _health_entry(name: str, configured: bool, healthy, error=None, mode: str = "") -> dict:
    import datetime
    return {"service": name, "enabled": bool(configured), "configured": bool(configured),
            "healthy": healthy, "last_checked": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "mode": mode, **({"error": error} if error else {})}


@router.get("/azure-health")
def azure_health():
    """Per-service Azure health. Never returns secrets. Each check is fast
    and guarded: unconfigured services report configured=False without any
    network call; configured-but-unreachable services report healthy=False."""
    from app.config import get_settings as _gs
    from app.services import azure_ml, azure_sql, content_safety, speech
    from app.services.cosmos import cosmos_health
    from app.services.providers import AzureEmbeddingProvider, AzureOpenAIProvider
    from app.services.telemetry import setup_telemetry
    from app.services.vectorstore import AzureSearchVectorStore
    s = _gs()
    out: dict[str, dict] = {}
    # Azure OpenAI
    if s.azure_openai_configured:
        try:
            h = AzureOpenAIProvider().health_check()
            out["azure_openai"] = _health_entry("azure_openai", True, h.get("reachable"), h.get("error"), "azure_openai")
        except Exception as e:
            out["azure_openai"] = _health_entry("azure_openai", True, False, str(e)[:200], "azure_openai")
    else:
        out["azure_openai"] = _health_entry("azure_openai", False, None, None, "mock" if s.LLM_PROVIDER == "mock" else s.LLM_PROVIDER)
    # AI Search
    if s.azure_search_configured:
        try:
            h = AzureSearchVectorStore().health_check()
            out["ai_search"] = _health_entry("ai_search", True, h.get("reachable"), h.get("error"), "azure_search")
        except Exception as e:
            out["ai_search"] = _health_entry("ai_search", True, False, str(e)[:200], "azure_search")
    else:
        out["ai_search"] = _health_entry("ai_search", False, None, None, s.VECTOR_STORE)
    # Document Intelligence
    out["document_intelligence"] = _health_entry(
        "document_intelligence", s.document_intelligence_configured, None, None,
        "azure_di" if s.DOCUMENT_PARSER == "azure_di" else "local")
    # Azure ML
    h = azure_ml.ml_health_check()
    out["ml"] = _health_entry("ml", h["configured"], h.get("reachable"), h.get("error"),
                              "azure_ml" if s.AZURE_ML_ENDPOINT_URL else "disabled")
    # Blob
    if s.blob_configured:
        try:
            from app.services.storage import AzureBlobStorageProvider
            h = AzureBlobStorageProvider().health_check()
            out["blob"] = _health_entry("blob", True, h.get("reachable"), h.get("error"), "azure_blob")
        except Exception as e:
            out["blob"] = _health_entry("blob", True, False, str(e)[:200], "azure_blob")
    else:
        out["blob"] = _health_entry("blob", False, None, None, "local")
    # Key Vault
    from app.services.keyvault import validate_key_vault_config
    h = validate_key_vault_config()
    out["key_vault"] = _health_entry("key_vault", h["configured"], h.get("reachable"), h.get("error"), "env" if not h["configured"] else "key_vault")
    # Azure SQL
    h = azure_sql.azure_sql_health()
    out["azure_sql"] = _health_entry("azure_sql", h["configured"], h.get("reachable"), h.get("error"), "azure_sql")
    # Cosmos
    h = cosmos_health()
    out["cosmos"] = _health_entry("cosmos", h["configured"], h.get("reachable"), h.get("error"), "cosmos")
    # Monitor / telemetry
    tel = setup_telemetry()
    out["monitor"] = _health_entry("monitor", bool(s.APPLICATIONINSIGHTS_CONNECTION_STRING),
                                   True if tel["mode"] in ("azure_monitor", "otel", "noop") else False,
                                   None, tel["mode"])
    # Content Safety + Speech (optional)
    out["content_safety"] = _health_entry("content_safety", s.content_safety_configured, None, None,
                                          "enabled" if content_safety.is_enabled() else "disabled")
    out["speech"] = _health_entry("speech", bool(s.AZURE_SPEECH_KEY and s.AZURE_SPEECH_REGION), None, None, "disabled")
    return {"deployment_profile": s.DEPLOYMENT_PROFILE, "services": out}


@router.get("/settings")
def get_settings_view():
    s = get_settings()
    return {"llm_provider": s.LLM_PROVIDER, "chat_model": s.CHAT_MODEL, "embedding_model": s.EMBEDDING_MODEL,
            "chunk_size": s.CHUNK_SIZE, "chunk_overlap": s.CHUNK_OVERLAP, "max_upload_mb": s.MAX_UPLOAD_MB,
            "runtime_overrides_session_only": dict(runtime_overrides),
            "note": "Secrets are never returned. PUT /settings only changes in-memory session-only overrides."}


@router.put("/settings")
def put_settings(payload: dict):
    allowed = {"llm_provider", "chat_model", "embedding_model", "chunk_size", "chunk_overlap"}
    applied = {k: v for k, v in payload.items() if k in allowed}
    runtime_overrides.update(applied)
    return {"detail": "Session-only runtime overrides applied (not persisted to env or disk)",
            "overrides": dict(runtime_overrides), "ignored_keys": [k for k in payload if k not in allowed]}
