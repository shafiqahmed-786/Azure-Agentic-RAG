"""Azure config tests: new fields, defaults, validation."""
import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings


def test_new_field_defaults():
    s = get_settings()
    assert s.AZURE_OPENAI_API_VERSION == "2024-10-21"
    assert s.DEPLOYMENT_PROFILE == "local"
    assert s.VECTOR_STORE == "auto"
    assert s.DOCUMENT_PARSER == "local"
    assert s.STORAGE_PROVIDER == "local"
    assert s.AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT == ""
    assert s.AZURE_BLOB_CONTAINER == "ragstudio"
    assert s.AZURE_KEY_VAULT_URL == ""
    assert s.APPLICATIONINSIGHTS_CONNECTION_STRING == ""
    assert s.LLM_TIMEOUT_S == 60
    assert s.DI_TIMEOUT_S == 120
    assert s.CONTENT_SAFETY_ENABLED is False
    assert s.KEY_VAULT_CACHE_TTL_S == 300


def test_invalid_deployment_profile():
    with pytest.raises(ValidationError):
        Settings(DEPLOYMENT_PROFILE="moon")


@pytest.mark.parametrize("field,value", [
    ("VECTOR_STORE", "elastic"), ("DOCUMENT_PARSER", "tesseract"),
    ("STORAGE_PROVIDER", "s3")])
def test_invalid_selectors(field, value):
    with pytest.raises(ValidationError):
        Settings(**{field: value})


def test_valid_selectors():
    s = Settings(DEPLOYMENT_PROFILE="azure-prod", VECTOR_STORE="azure_search",
                 DOCUMENT_PARSER="azure_di", STORAGE_PROVIDER="azure_blob")
    assert s.DEPLOYMENT_PROFILE == "azure-prod"
    assert s.VECTOR_STORE == "azure_search"


def test_configured_properties():
    s = Settings(AZURE_OPENAI_ENDPOINT="https://x.openai.azure.com",
                 AZURE_OPENAI_API_KEY="k", AZURE_OPENAI_CHAT_DEPLOYMENT="gpt-4o")
    assert s.azure_openai_configured is True
    assert Settings().azure_openai_configured is False
    assert Settings().azure_search_configured is False
    assert Settings().content_safety_configured is False
