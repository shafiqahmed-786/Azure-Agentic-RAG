"""Blob / file storage providers.

- ``StorageProvider`` ABC: upload/download/list/delete/metadata. Methods
  return OPAQUE ids/paths only (``workspace_id/document_id/filename``) —
  NEVER signed URLs. A short-lived user-delegation SAS helper exists
  (15-min expiry, read-only) but its token is returned separately and is
  never persisted or embedded in upload/download results.
- ``LocalStorageProvider`` preserves the existing UPLOAD_DIR behaviour.
- ``AzureBlobStorageProvider`` uses Entra ID (``DefaultAzureCredential``)
  by default; account-key auth only when AZURE_BLOB_ACCOUNT_KEY is
  explicitly configured. ``azure-storage-blob`` is imported lazily.
- Workspace-scoped blob paths: ``{workspace_id}/{document_id}/{filename}``.
- Size limit enforced from MAX_UPLOAD_MB.
"""
from __future__ import annotations

import hashlib
import logging
import os
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import get_settings
from app.services.extraction import sanitize_filename
from app.services.providers import ProviderNotConfigured

logger = logging.getLogger(__name__)


class StorageProvider(ABC):
    name: str = "base"

    @abstractmethod
    def upload(self, workspace_id: str, document_id: str, filename: str,
               data: bytes, content_type: str = "") -> dict: ...
    @abstractmethod
    def download(self, workspace_id: str, document_id: str, filename: str) -> bytes: ...
    @abstractmethod
    def delete(self, workspace_id: str, document_id: str, filename: str | None = None) -> None: ...
    @abstractmethod
    def list(self, workspace_id: str, document_id: str | None = None) -> list[dict]: ...
    @abstractmethod
    def metadata(self, workspace_id: str, document_id: str, filename: str) -> dict: ...

    @staticmethod
    def blob_path(workspace_id: str, document_id: str, filename: str) -> str:
        return f"{workspace_id}/{document_id}/{sanitize_filename(filename)}"

    def health_check(self) -> dict:
        return {"configured": True, "reachable": None, "latency_ms": None, "error": None}


class LocalStorageProvider(StorageProvider):
    name = "local"

    def __init__(self, base_dir: str | None = None):
        self.base = Path(base_dir or get_settings().UPLOAD_DIR)

    def _path(self, workspace_id: str, document_id: str, filename: str) -> Path:
        return self.base / workspace_id / document_id / sanitize_filename(filename)

    def upload(self, workspace_id, document_id, filename, data, content_type=""):
        s = get_settings()
        if len(data) > s.MAX_UPLOAD_MB * 1024 * 1024:
            raise ValueError(f"File exceeds MAX_UPLOAD_MB={s.MAX_UPLOAD_MB}")
        p = self._path(workspace_id, document_id, filename)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return {"id": self.blob_path(workspace_id, document_id, filename),
                "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                "content_type": content_type, "provider": "local"}

    def download(self, workspace_id, document_id, filename):
        p = self._path(workspace_id, document_id, filename)
        if not p.exists():
            raise FileNotFoundError(f"Blob not found: {self.blob_path(workspace_id, document_id, filename)}")
        return p.read_bytes()

    def delete(self, workspace_id, document_id, filename=None):
        if filename:
            p = self._path(workspace_id, document_id, filename)
            if p.exists():
                p.unlink()
        else:
            import shutil
            d = self.base / workspace_id / document_id
            if d.exists():
                shutil.rmtree(d)

    def list(self, workspace_id, document_id=None):
        root = self.base / workspace_id / (document_id or "")
        if not root.exists():
            return []
        return [{"id": str(p.relative_to(self.base)).replace(os.sep, "/"),
                 "size_bytes": p.stat().st_size}
                for p in sorted(root.rglob("*")) if p.is_file()]

    def metadata(self, workspace_id, document_id, filename):
        p = self._path(workspace_id, document_id, filename)
        if not p.exists():
            raise FileNotFoundError("Blob not found")
        data = p.read_bytes()
        return {"id": self.blob_path(workspace_id, document_id, filename),
                "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


class AzureBlobStorageProvider(StorageProvider):
    name = "azure_blob"

    def __init__(self, service_client=None):
        s = get_settings()
        if not s.AZURE_BLOB_ACCOUNT_URL:
            raise ProviderNotConfigured("Blob storage not configured: set AZURE_BLOB_ACCOUNT_URL")
        self.s = s
        self._service_client = service_client

    def _client(self):
        if self._service_client is not None:
            return self._service_client
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobServiceClient
        if self.s.AZURE_BLOB_ACCOUNT_KEY:
            self._service_client = BlobServiceClient(
                account_url=self.s.AZURE_BLOB_ACCOUNT_URL, credential=self.s.AZURE_BLOB_ACCOUNT_KEY)
        else:
            self._service_client = BlobServiceClient(
                account_url=self.s.AZURE_BLOB_ACCOUNT_URL, credential=DefaultAzureCredential())
        return self._service_client

    def _container(self):
        return self._client().get_container_client(self.s.AZURE_BLOB_CONTAINER)

    def upload(self, workspace_id, document_id, filename, data, content_type=""):
        s = get_settings()
        if len(data) > s.MAX_UPLOAD_MB * 1024 * 1024:
            raise ValueError(f"File exceeds MAX_UPLOAD_MB={s.MAX_UPLOAD_MB}")
        path = self.blob_path(workspace_id, document_id, filename)
        self._container().upload_blob(name=path, data=data, overwrite=True,
                                      content_type=content_type or "application/octet-stream")
        return {"id": path, "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "content_type": content_type, "provider": "azure_blob"}

    def download(self, workspace_id, document_id, filename):
        path = self.blob_path(workspace_id, document_id, filename)
        return self._container().download_blob(path).readall()

    def delete(self, workspace_id, document_id, filename=None):
        container = self._container()
        if filename:
            container.delete_blob(self.blob_path(workspace_id, document_id, filename))
        else:
            prefix = f"{workspace_id}/{document_id}/"
            for blob in container.list_blobs(name_starts_with=prefix):
                container.delete_blob(blob.name)

    def list(self, workspace_id, document_id=None):
        prefix = f"{workspace_id}/" + (f"{document_id}/" if document_id else "")
        return [{"id": b.name, "size_bytes": getattr(b, "size", None)}
                for b in self._container().list_blobs(name_starts_with=prefix)]

    def metadata(self, workspace_id, document_id, filename):
        path = self.blob_path(workspace_id, document_id, filename)
        props = self._container().get_blob_client(path).get_blob_properties()
        return {"id": path, "size_bytes": props.size,
                "content_type": props.content_settings.content_type if props.content_settings else ""}

    def generate_read_sas(self, workspace_id: str, document_id: str, filename: str,
                          minutes: int = 15) -> str:
        """Short-lived read-only user-delegation SAS TOKEN (not a URL).
        Never stored; callers must not persist it. Requires Entra auth."""
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobSasPermissions, generate_blob_sas
        client = self._client()
        delegation_key = client.get_user_delegation_key(
            key_start_time=datetime.now(timezone.utc),
            key_expiry_time=datetime.now(timezone.utc) + timedelta(minutes=minutes))
        from urllib.parse import urlparse
        account = urlparse(self.s.AZURE_BLOB_ACCOUNT_URL).netloc.split(".")[0]
        return generate_blob_sas(
            account_name=account, container_name=self.s.AZURE_BLOB_CONTAINER,
            blob_name=self.blob_path(workspace_id, document_id, filename),
            user_delegation_key=delegation_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.now(timezone.utc) + timedelta(minutes=minutes))

    def health_check(self) -> dict:
        import time
        t0 = time.time()
        try:
            self._container().get_container_properties()
            return {"configured": True, "reachable": True,
                    "latency_ms": int((time.time() - t0) * 1000), "error": None}
        except Exception as e:
            return {"configured": True, "reachable": False,
                    "latency_ms": int((time.time() - t0) * 1000),
                    "error": f"{type(e).__name__}: {str(e)[:200]}"}


def get_storage_provider() -> StorageProvider:
    s = get_settings()
    if (s.STORAGE_PROVIDER or "local").lower() == "azure_blob":
        return AzureBlobStorageProvider()
    return LocalStorageProvider()
