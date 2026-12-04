"""CosmosDB checkpointer adapter (thin, lazy).

Reuses the concepts of upstream ``project/common/cosmosdb_checkpointer.py``
(AsyncCosmosDBSaver over a Cosmos DB container) but is only activated when
AZURE_COSMOSDB_ENDPOINT / AZURE_COSMOSDB_KEY / AZURE_COSMOSDB_NAME /
AZURE_COSMOSDB_CONTAINER_NAME are all set. ``azure-cosmos`` is never imported
at module import time; the adapter raises NotConfigured otherwise.
"""
from __future__ import annotations

from app.config import get_settings
from app.services.providers import ProviderNotConfigured


def cosmos_configured() -> bool:
    s = get_settings()
    return bool(s.AZURE_COSMOSDB_ENDPOINT and s.AZURE_COSMOSDB_KEY
                and s.AZURE_COSMOSDB_NAME and s.AZURE_COSMOSDB_CONTAINER_NAME)


def get_cosmos_checkpointer():
    """Return an AsyncCosmosDBSaver-equivalent if configured, else raise."""
    if not cosmos_configured():
        raise ProviderNotConfigured(
            "CosmosDB checkpointer not configured: set AZURE_COSMOSDB_ENDPOINT, "
            "AZURE_COSMOSDB_KEY, AZURE_COSMOSDB_NAME, AZURE_COSMOSDB_CONTAINER_NAME")
    try:
        from common.cosmosdb_checkpointer import AsyncCosmosDBSaver  # upstream, optional
    except Exception as e:  # pragma: no cover - azure-cosmos not installed in dev
        raise ProviderNotConfigured(
            "azure-cosmos / upstream CosmosDB saver unavailable in this environment") from e
    s = get_settings()
    return AsyncCosmosDBSaver(endpoint=s.AZURE_COSMOSDB_ENDPOINT, key=s.AZURE_COSMOSDB_KEY,
                              database_name=s.AZURE_COSMOSDB_NAME,
                              container_name=s.AZURE_COSMOSDB_CONTAINER_NAME)
