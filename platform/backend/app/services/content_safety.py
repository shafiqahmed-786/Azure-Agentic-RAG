"""Azure AI Content Safety — optional pre-check for chat input.

- Disabled when unconfigured (no endpoint/key) and NEVER blocks mock/local
  by default: ``CONTENT_SAFETY_ENABLED`` must be True AND the service
  configured for any check to run.
- ``analyze_text`` returns ``{flagged, enabled, categories, ...}`` where
  categories map Hate/Sexual/Violence/SelfHarm -> severity (0/2/4/6).
  ``flagged`` is True when any configured category severity >=
  CONTENT_SAFETY_THRESHOLD (default 4).
- REST only; ``azure-ai-contentsafety`` SDK is NOT required.
"""
from __future__ import annotations

import logging
import time

import httpx

from app.config import get_settings
from app.services.providers import ProviderNotConfigured

logger = logging.getLogger(__name__)

CATEGORIES = ("Hate", "Sexual", "Violence", "SelfHarm")


def is_enabled() -> bool:
    s = get_settings()
    return bool(s.CONTENT_SAFETY_ENABLED and s.content_safety_configured)


def analyze_text(text: str, categories: tuple[str, ...] | None = None) -> dict:
    """Analyse text. When disabled/unconfigured returns
    ``{flagged: False, enabled: False, ...}`` without any network call."""
    s = get_settings()
    if not is_enabled():
        return {"flagged": False, "enabled": False, "categories": {}, "error": None}
    url = (f"{s.AZURE_CONTENT_SAFETY_ENDPOINT.rstrip('/')}"
           f"/contentsafety/text:analyze?api-version=2024-09-01")
    payload = {"text": text, "categories": list(categories or CATEGORIES),
               "outputType": "EightSeverityLevels"}
    try:
        r = httpx.post(url, headers={"Ocp-Apim-Subscription-Key": s.AZURE_CONTENT_SAFETY_KEY,
                                     "Content-Type": "application/json"},
                       json=payload, timeout=s.CONTENT_SAFETY_TIMEOUT_S)
        r.raise_for_status()
    except Exception as e:
        # Fail-open with a logged error: a safety-service outage must not
        # take chat down; the failure is surfaced in the result.
        logger.warning("Content Safety call failed (fail-open): %s", e)
        return {"flagged": False, "enabled": True, "categories": {},
                "error": f"{type(e).__name__}: {str(e)[:200]}"}
    body = r.json()
    cats = {}
    for item in body.get("categoriesAnalysis", []):
        cats[item.get("category", "")] = int(item.get("severity", 0))
    flagged = any(sev >= s.CONTENT_SAFETY_THRESHOLD for sev in cats.values())
    return {"flagged": flagged, "enabled": True, "categories": cats, "error": None}


def check_message(text: str) -> bool:
    """True when the message is ALLOWED (not flagged). Default: allowed."""
    return not analyze_text(text).get("flagged", False)


def health_check() -> dict:
    s = get_settings()
    if not s.content_safety_configured:
        return {"configured": False, "reachable": None, "latency_ms": None, "error": None}
    t0 = time.time()
    try:
        analyze_text("health check") if s.CONTENT_SAFETY_ENABLED else None
        return {"configured": True, "reachable": None, "latency_ms": None,
                "error": None, "enabled": bool(s.CONTENT_SAFETY_ENABLED)}
    except Exception as e:  # pragma: no cover - defensive
        return {"configured": True, "reachable": False,
                "latency_ms": int((time.time() - t0) * 1000),
                "error": f"{type(e).__name__}: {str(e)[:200]}"}
