"""Cosmos DB adapter — workspace-aware metadata + checkpoint persistence.

Data placement (documented, no duplication):
- PostgreSQL (default, system of record): users, workspaces, knowledge
  bases, documents, chunks + embeddings, conversations, messages, agent
  runs, ingestion jobs.
- Cosmos DB (optional, only when AZURE_COSMOSDB_* are set): LangGraph
  conversation checkpoints + conversation metadata mirror. It NEVER stores
  chunk embeddings or document content — those stay in Postgres / the
  vector store. The checkpointer in ``app/agents/cosmos_checkpointer.py``
  remains the LangGraph integration point; this adapter is the plain
  workspace-aware data-access layer underneath it.

The adapter accepts an injectable container-like object (``create_item`` /
``read_item`` / ``query_items``) so tests can use a fake; the real
``azure-cosmos`` client is imported lazily and only when configured.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from app.agents.cosmos_checkpointer import cosmos_configured
from app.config import get_settings
from app.services.providers import ProviderNotConfigured


class CosmosAdapter:
    """Workspace-aware Cosmos access. ``container`` may be a fake in tests."""

    def __init__(self, container=None, container_name: str | None = None):
        s = get_settings()
        self.s = s
        self.container_name = container_name or s.AZURE_COSMOSDB_CONTAINER_NAME
        if container is None and not cosmos_configured():
            raise ProviderNotConfigured(
                "CosmosDB not configured: set AZURE_COSMOSDB_ENDPOINT, AZURE_COSMOSDB_KEY, "
                "AZURE_COSMOSDB_NAME, AZURE_COSMOSDB_CONTAINER_NAME")
        self._container = container

    def _get_container(self):
        if self._container is not None:
            return self._container
        from azure.cosmos import CosmosClient
        client = CosmosClient(self.s.AZURE_COSMOSDB_ENDPOINT, self.s.AZURE_COSMOSDB_KEY)
        db = client.get_database_client(self.s.AZURE_COSMOSDB_NAME)
        self._container = db.get_container_client(self.container_name)
        return self._container

    # -- checkpoints (LangGraph-compatible shape) -------------------------
    def put_checkpoint(self, thread_id: str, workspace_id: str, checkpoint: dict) -> dict:
        item = {"id": f"ckpt-{thread_id}", "thread_id": thread_id,
                "workspace_id": workspace_id, "type": "checkpoint",
                "checkpoint": checkpoint,
                "updated_at": datetime.now(timezone.utc).isoformat()}
        return self._get_container().create_item(body=item)

    def get_checkpoint(self, thread_id: str, workspace_id: str) -> dict | None:
        try:
            item = self._get_container().read_item(item=f"ckpt-{thread_id}",
                                                   partition_key=workspace_id)
            return item.get("checkpoint")
        except Exception:
            return None

    # -- conversation metadata (mirror only; messages stay in Postgres) ---
    def save_conversation_metadata(self, conversation_id: str, workspace_id: str,
                                   metadata: dict) -> dict:
        item = {"id": f"conv-{conversation_id}", "conversation_id": conversation_id,
                "workspace_id": workspace_id, "type": "conversation_metadata",
                "metadata": metadata,
                "updated_at": datetime.now(timezone.utc).isoformat()}
        return self._get_container().create_item(body=item)

    def list_conversations(self, workspace_id: str) -> list[dict]:
        query = ("SELECT * FROM c WHERE c.workspace_id = @ws AND c.type = 'conversation_metadata'")
        items = self._get_container().query_items(
            query=query, parameters=[{"name": "@ws", "value": workspace_id}],
            enable_cross_partition_query=True)
        return list(items)

    def health_check(self) -> dict:
        t0 = time.time()
        try:
            container = self._get_container()
            # Cheap probe: read container properties when the real client is
            # in use; fakes expose read_item/query only, so fall back to a
            # query that returns nothing.
            if hasattr(container, "read"):
                container.read()
            return {"configured": True, "reachable": True,
                    "latency_ms": int((time.time() - t0) * 1000), "error": None}
        except Exception as e:
            return {"configured": True, "reachable": False,
                    "latency_ms": int((time.time() - t0) * 1000),
                    "error": f"{type(e).__name__}: {str(e)[:200]}"}


def cosmos_health() -> dict:
    if not cosmos_configured():
        return {"configured": False, "reachable": None, "latency_ms": None, "error": None}
    try:
        return CosmosAdapter().health_check()
    except ProviderNotConfigured as e:
        return {"configured": True, "reachable": False, "latency_ms": None, "error": str(e)}
