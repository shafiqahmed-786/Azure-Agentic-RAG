"""Blob storage + Key Vault tests (fakes only — no live Azure calls)."""
import pytest

from app.config import get_settings
from app.services import keyvault
from app.services.keyvault import get_secret, resolve_secret, validate_key_vault_config
from app.services.providers import ProviderNotConfigured
from app.services.storage import (
    AzureBlobStorageProvider, LocalStorageProvider, get_storage_provider)


# --- local storage ---------------------------------------------------------
def test_local_storage_roundtrip(tmp_path):
    store = LocalStorageProvider(base_dir=str(tmp_path))
    rec = store.upload("ws1", "d1", "a.txt", b"hello", "text/plain")
    assert rec["id"] == "ws1/d1/a.txt"
    assert "http" not in str(rec) and "sig=" not in str(rec)
    assert store.download("ws1", "d1", "a.txt") == b"hello"
    assert store.metadata("ws1", "d1", "a.txt")["size_bytes"] == 5
    assert len(store.list("ws1", "d1")) == 1
    store.delete("ws1", "d1", "a.txt")
    with pytest.raises(FileNotFoundError):
        store.download("ws1", "d1", "a.txt")


def test_local_storage_size_limit(monkeypatch, tmp_path):
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    get_settings.cache_clear()
    try:
        with pytest.raises(ValueError, match="MAX_UPLOAD_MB"):
            LocalStorageProvider(base_dir=str(tmp_path)).upload("ws", "d", "a.txt", b"x")
    finally:
        monkeypatch.delenv("MAX_UPLOAD_MB", raising=False)
        get_settings.cache_clear()


def test_storage_selector_default_local():
    assert isinstance(get_storage_provider(), LocalStorageProvider)


# --- azure blob with a fake client -----------------------------------------
class FakeBlob:
    def __init__(self, name, size=1):
        self.name = name
        self.size = size


class FakeDownload:
    def __init__(self, data):
        self._data = data
    def readall(self):
        return self._data


class FakeBlobClient:
    def __init__(self):
        self.props_size = 5
    def get_blob_properties(self):
        class Props: pass
        p = Props(); p.size = 5
        class CS: content_type = "text/plain"
        p.content_settings = CS()
        return p


class FakeContainer:
    def __init__(self):
        self.blobs = {}
        self.deleted = []
    def upload_blob(self, name, data, overwrite=True, content_type=None):
        self.blobs[name] = data
    def download_blob(self, name):
        return FakeDownload(self.blobs[name])
    def delete_blob(self, name):
        self.deleted.append(name)
        self.blobs.pop(name, None)
    def list_blobs(self, name_starts_with=None):
        return [FakeBlob(n, len(v)) for n, v in self.blobs.items()
                if not name_starts_with or n.startswith(name_starts_with)]
    def get_blob_client(self, name):
        return FakeBlobClient()
    def get_container_properties(self):
        return {}


class FakeServiceClient:
    def __init__(self):
        self.container = FakeContainer()
    def get_container_client(self, name):
        return self.container


@pytest.fixture
def blob_env(monkeypatch):
    monkeypatch.setenv("AZURE_BLOB_ACCOUNT_URL", "https://example.blob.core.windows.net")
    monkeypatch.setenv("STORAGE_PROVIDER", "azure_blob")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_azure_blob_roundtrip_no_sas_in_outputs(blob_env):
    fake = FakeServiceClient()
    store = AzureBlobStorageProvider(service_client=fake)
    rec = store.upload("ws1", "d1", "a.txt", b"hello", "text/plain")
    # Outputs must be opaque ids/paths only — never a signed URL.
    assert rec["id"] == "ws1/d1/a.txt"
    assert "http" not in str(rec) and "sig=" not in str(rec) and "?" not in rec["id"]
    assert store.download("ws1", "d1", "a.txt") == b"hello"
    assert store.metadata("ws1", "d1", "a.txt")["size_bytes"] == 5
    assert store.list("ws1", "d1")[0]["id"] == "ws1/d1/a.txt"
    store.delete("ws1", "d1", "a.txt")
    assert "ws1/d1/a.txt" in fake.container.deleted


def test_azure_blob_unconfigured(monkeypatch):
    monkeypatch.delenv("AZURE_BLOB_ACCOUNT_URL", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(ProviderNotConfigured):
            AzureBlobStorageProvider()
    finally:
        get_settings.cache_clear()


# --- key vault --------------------------------------------------------------
class FakeSecret:
    def __init__(self, value):
        self.value = value


class FakeVaultClient:
    def __init__(self):
        self.calls = []
    def get_secret(self, name):
        self.calls.append(name)
        return FakeSecret(f"vault-value-for-{name}")
    def list_properties_of_secrets(self, max_page_size=1):
        return [object()]


def test_keyvault_fallback_no_vault_url(monkeypatch):
    monkeypatch.delenv("AZURE_KEY_VAULT_URL", raising=False)
    get_settings.cache_clear()
    try:
        assert get_secret("anything") is None
        assert validate_key_vault_config()["configured"] is False
    finally:
        get_settings.cache_clear()


def test_keyvault_cache(monkeypatch):
    monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://example.vault.azure.net")
    get_settings.cache_clear()
    keyvault.clear_cache()
    fake = FakeVaultClient()
    try:
        assert get_secret("my-secret", client=fake) == "vault-value-for-my-secret"
        assert get_secret("my-secret", client=fake) == "vault-value-for-my-secret"
        assert fake.calls.count("my-secret") == 1  # second call served from cache
        assert validate_key_vault_config(client=fake)["reachable"] is True
    finally:
        monkeypatch.delenv("AZURE_KEY_VAULT_URL", raising=False)
        keyvault.clear_cache()
        get_settings.cache_clear()


def test_resolve_secret_env_first(monkeypatch):
    monkeypatch.setenv("MY_TEST_SECRET_X", "from-env")
    assert resolve_secret("MY_TEST_SECRET_X", "my-secret") == "from-env"
    monkeypatch.delenv("MY_TEST_SECRET_X")
    monkeypatch.delenv("AZURE_KEY_VAULT_URL", raising=False)
    get_settings.cache_clear()
    try:
        assert resolve_secret("MY_TEST_SECRET_X", "my-secret") == ""
    finally:
        get_settings.cache_clear()
