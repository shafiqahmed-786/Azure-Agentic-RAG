"""Azure Key Vault secret access with in-memory TTL cache.

- Env vars win: ``get_secret`` falls back to Key Vault ONLY when the matching
  env var is empty (see ``resolve_secret``), and ``AZURE_KEY_VAULT_URL`` being
  empty means plain env-var behaviour — local defaults never change.
- ``SecretClient`` / ``DefaultAzureCredential`` are imported lazily so the
  module imports fine without ``azure-identity`` / ``azure-keyvault-secrets``
  installed.
- A client object can be injected (``get_secret(name, client=...)``) for tests.
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

from app.config import get_settings

logger = logging.getLogger(__name__)

_cache: dict[str, tuple[str, float]] = {}
_client = None


@dataclass
class KeyVaultStatus:
    configured: bool
    reachable: bool | None
    error: str | None = None


def _get_client():
    global _client
    if _client is not None:
        return _client
    s = get_settings()
    if not s.AZURE_KEY_VAULT_URL:
        return None
    from azure.identity import DefaultAzureCredential
    from azure.keyvault.secrets import SecretClient
    _client = SecretClient(vault_url=s.AZURE_KEY_VAULT_URL, credential=DefaultAzureCredential())
    return _client


def get_secret(name: str, client=None, use_cache: bool = True) -> str | None:
    """Return the secret value, or None when unavailable. Never raises for a
    missing vault / missing secret in the fallback path — callers treat None
    as 'not found' and fall back to env vars."""
    s = get_settings()
    ttl = s.KEY_VAULT_CACHE_TTL_S
    if use_cache and name in _cache:
        value, expires = _cache[name]
        if time.time() < expires:
            return value
        del _cache[name]
    cli = client if client is not None else _get_client()
    if cli is None:
        return None
    try:
        secret = cli.get_secret(name)
        value = secret.value if hasattr(secret, "value") else str(secret)
    except Exception as e:
        logger.warning("Key Vault get_secret(%s) failed: %s", name, e)
        return None
    if use_cache:
        _cache[name] = (value, time.time() + ttl)
    return value


def resolve_secret(env_name: str, vault_name: str | None = None) -> str:
    """Env first, Key Vault fallback. Returns "" when neither has a value."""
    val = os.environ.get(env_name, "")
    if val:
        return val
    if not get_settings().AZURE_KEY_VAULT_URL:
        return ""
    return get_secret(vault_name or env_name.lower().replace("_", "-")) or ""


def validate_key_vault_config(client=None) -> dict:
    """Startup validation helper: {configured, reachable, error?} — no secrets."""
    s = get_settings()
    if not s.AZURE_KEY_VAULT_URL:
        return {"configured": False, "reachable": None, "error": None}
    try:
        cli = client if client is not None else _get_client()
        if cli is None:
            return {"configured": True, "reachable": False, "error": "client unavailable"}
        # A list-properties probe validates auth without returning secret values.
        list(cli.list_properties_of_secrets(max_page_size=1))
        return {"configured": True, "reachable": True, "error": None}
    except Exception as e:
        return {"configured": True, "reachable": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}


def clear_cache() -> None:
    _cache.clear()
