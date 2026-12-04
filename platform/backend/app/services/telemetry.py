"""OpenTelemetry setup + redaction.

- Azure Monitor exporter is used ONLY when APPLICATIONINSIGHTS_CONNECTION_STRING
  is set; otherwise a console/no-op setup is used.
- When ``opentelemetry`` is not installed, a stdlib-only in-memory tracer is
  used so the app and tests never crash on a missing optional dependency.
- ``redact()`` strips document contents, passwords, keys, tokens and prompt
  bodies over N chars. Span attributes recorded here contain SAFE metadata
  only (counts, latencies, ids) — never prompt/response bodies or secrets.
  Tests prove a secret string never appears in exported span attributes.
"""
from __future__ import annotations

import contextvars
import logging
import re
import time
import uuid
from contextlib import contextmanager

from app.config import get_settings

logger = logging.getLogger(__name__)

MAX_ATTR_CHARS = 200
_correlation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("correlation_id", default=None)

_SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|api_key)\s*[:=]\s*['\"]?[^'\"\s,}]+"),
    re.compile(r"(?i)(password|passwd|pwd|secret|token|bearer)\s*[:=]\s*['\"]?[^'\"\s,}]+"),
    re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/=]+"),
    re.compile(r"sk-[A-Za-z0-9\-_]{8,}"),
    re.compile(r"(?i)(api-key|Ocp-Apim-Subscription-Key)\s*[:=]\s*[^'\"\s,}]+"),
]


def get_correlation_id() -> str:
    cid = _correlation_id.get()
    if not cid:
        cid = str(uuid.uuid4())
        _correlation_id.set(cid)
    return cid


def set_correlation_id(value: str | None) -> None:
    _correlation_id.set(value)


def redact(value, max_chars: int = MAX_ATTR_CHARS) -> str:
    """Redact secrets and truncate long bodies. Safe for span attributes."""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    if len(text) > max_chars:
        text = text[:max_chars] + "…[truncated]"
    return text


class _InMemorySpan:
    def __init__(self, name: str, attributes: dict | None = None):
        self.name = name
        self.attributes = {k: (redact(v) if isinstance(v, str) else v) for k, v in (attributes or {}).items()}
        self.started = time.time()
        self.ended: float | None = None
        self.status: str = "ok"
        self.error: str | None = None

    def set_attribute(self, key: str, value) -> None:
        self.attributes[key] = redact(value) if isinstance(value, str) else value

    def record_exception(self, exc: BaseException) -> None:
        self.status = "error"
        self.error = redact(str(exc))


# In-memory exported spans (used when OTEL is absent, and as a test hook).
EXPORTED_SPANS: list[_InMemorySpan] = []
_tracer_provider = None
_otel_tracer = None


@contextmanager
def span(name: str, attributes: dict | None = None):
    """Context manager yielding a span; attributes are redacted on write."""
    safe = {k: (redact(v) if isinstance(v, str) else v) for k, v in (attributes or {}).items()}
    safe["correlation_id"] = get_correlation_id()
    if _otel_tracer is not None:
        try:
            with _otel_tracer.start_as_current_span(name, attributes=safe) as otel_span:
                yield otel_span
            return
        except Exception:
            pass  # fall through to in-memory span
    sp = _InMemorySpan(name, safe)
    try:
        yield sp
    except Exception as e:
        sp.record_exception(e)
        raise
    finally:
        sp.ended = time.time()
        sp.attributes["duration_ms"] = int((sp.ended - sp.started) * 1000)
        EXPORTED_SPANS.append(sp)


def get_tracer(name: str = "agentic-rag-studio"):
    """Return an OTEL tracer when configured, else a shim with start_span."""
    global _otel_tracer
    if _otel_tracer is not None:
        return _otel_tracer
    try:
        from opentelemetry import trace
        _otel_tracer = trace.get_tracer(name)
        return _otel_tracer
    except Exception:
        return None


def setup_telemetry(app=None) -> dict:
    """Configure tracing. Returns {mode, exporter}.

    mode is one of: "azure_monitor" | "otel" | "noop". Never raises.
    """
    global _tracer_provider, _otel_tracer
    s = get_settings()
    conn = s.APPLICATIONINSIGHTS_CONNECTION_STRING
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        if _tracer_provider is None:
            _tracer_provider = TracerProvider()
            trace.set_tracer_provider(_tracer_provider)
        _otel_tracer = trace.get_tracer("agentic-rag-studio")
        if conn:
            try:
                from azure.monitor.opentelemetry import configure_azure_monitor
                configure_azure_monitor(connection_string=conn)
                return {"mode": "azure_monitor", "exporter": "azure_monitor"}
            except Exception as e:
                logger.warning("Azure Monitor exporter unavailable: %s", e)
                return {"mode": "otel", "exporter": "none", "error": str(e)[:200]}
        if app is not None:
            try:
                from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
                FastAPIInstrumentor.instrument_app(app)
            except Exception:
                pass
        return {"mode": "otel", "exporter": "none"}
    except Exception:
        return {"mode": "noop", "exporter": "in_memory"}


def record_llm_call(provider: str, model: str, prompt_tokens: int,
                    completion_tokens: int, latency_ms: int) -> None:
    with span("llm.call", {"provider": provider, "model": model,
                           "prompt_tokens": prompt_tokens,
                           "completion_tokens": completion_tokens,
                           "latency_ms": latency_ms}):
        pass


def record_retrieval(mode: str, top_k: int, latency_ms: int, chunk_count: int) -> None:
    with span("retrieval.query", {"mode": mode, "top_k": top_k,
                                  "latency_ms": latency_ms, "chunk_count": chunk_count}):
        pass


def record_ingestion(document_id: str, chunk_count: int, latency_ms: int, status: str) -> None:
    with span("ingestion.process", {"document_id": document_id, "chunk_count": chunk_count,
                                    "latency_ms": latency_ms, "status": status}):
        pass


def correlation_id_middleware(app):
    """Starlette middleware adding/propagating X-Correlation-ID. Usage:
    ``app.add_middleware(CorrelationIdMiddleware)`` (class below) or
    ``correlation_id_middleware(app)`` to wrap manually."""
    from starlette.middleware.base import BaseHTTPMiddleware

    class _CorrelationIdMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
            set_correlation_id(cid)
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = cid
            return response

    app.add_middleware(_CorrelationIdMiddleware)
    return app


class CorrelationIdMiddleware:
    """Importable middleware class for ``app.add_middleware(...)``."""

    def __init__(self, app):
        from starlette.middleware.base import BaseHTTPMiddleware

        class _Inner(BaseHTTPMiddleware):
            async def dispatch(self, request, call_next):
                cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
                set_correlation_id(cid)
                response = await call_next(request)
                response.headers["X-Correlation-ID"] = cid
                return response

        self._inner = _Inner(app)

    async def __call__(self, scope, receive, send):
        await self._inner(scope, receive, send)
