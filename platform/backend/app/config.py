"""Environment config (pydantic-settings, no prefix, no hardcoded secrets)."""
from __future__ import annotations

import logging
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)
DEV_SECRET = "dev-only-insecure-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ENV: str = "development"
    SECRET_KEY: str = DEV_SECRET
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    DATABASE_URL: str = "sqlite:///./studio.db"
    REDIS_URL: str = "redis://localhost:6379/0"
    LLM_PROVIDER: str = "mock"
    CHAT_MODEL: str = ""
    EMBEDDING_MODEL: str = ""
    AZURE_OPENAI_ENDPOINT: str = ""
    AZURE_OPENAI_API_KEY: str = ""
    AZURE_OPENAI_CHAT_DEPLOYMENT: str = ""
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT: str = ""
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = ""
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    AZURE_SEARCH_ENDPOINT: str = ""
    AZURE_SEARCH_KEY: str = ""
    AZURE_SEARCH_INDEX: str = ""
    TAVILY_API_KEY: str = ""
    MAX_UPLOAD_MB: int = 25
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 200
    SQL_AGENT_TIMEOUT_S: int = 10
    CORS_ORIGINS: str = "*"
    UPLOAD_DIR: str = "./uploads"
    AZURE_COSMOSDB_ENDPOINT: str = ""
    AZURE_COSMOSDB_KEY: str = ""
    AZURE_COSMOSDB_NAME: str = ""
    AZURE_COSMOSDB_CONTAINER_NAME: str = ""
    # Cost estimates (USD per 1k tokens) — labelled estimates only.
    COST_PER_1K_INPUT: float = 0.005
    COST_PER_1K_OUTPUT: float = 0.015
    COST_PER_1K_EMBEDDING: float = 0.0001

    # --- Azure V2 additions (all default empty/disabled; local/mock stays default) ---
    AZURE_OPENAI_API_VERSION: str = "2024-10-21"
    AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT: str = ""
    AZURE_DOCUMENT_INTELLIGENCE_KEY: str = ""
    AZURE_DOCUMENT_INTELLIGENCE_API_VERSION: str = "2024-11-30"
    AZURE_BLOB_ACCOUNT_URL: str = ""
    AZURE_BLOB_CONTAINER: str = "ragstudio"
    AZURE_BLOB_ACCOUNT_KEY: str = ""  # only if key auth explicitly configured; Entra preferred
    AZURE_KEY_VAULT_URL: str = ""
    KEY_VAULT_CACHE_TTL_S: int = 300
    AZURE_ML_WORKSPACE: str = ""
    AZURE_ML_ENDPOINT_URL: str = ""
    AZURE_ML_ENDPOINT_KEY: str = ""
    AZURE_ML_EMBEDDING_DIM: int = 1536
    AZURE_SUBSCRIPTION_ID: str = ""
    AZURE_RESOURCE_GROUP: str = ""
    AZURE_CONTENT_SAFETY_ENDPOINT: str = ""
    AZURE_CONTENT_SAFETY_KEY: str = ""
    CONTENT_SAFETY_ENABLED: bool = False
    CONTENT_SAFETY_THRESHOLD: int = 4  # Azure severity 0/2/4/6; flag at >= this
    AZURE_SPEECH_KEY: str = ""
    AZURE_SPEECH_REGION: str = ""
    AZURE_SQL_CONNECTION_STRING: str = ""
    AZURE_SQL_TIMEOUT_S: int = 30
    APPLICATIONINSIGHTS_CONNECTION_STRING: str = ""
    DEPLOYMENT_PROFILE: str = "local"  # local|azure-dev|azure-staging|azure-prod
    VECTOR_STORE: str = "auto"  # auto|pgvector|azure_search
    DOCUMENT_PARSER: str = "local"  # local|azure_di
    STORAGE_PROVIDER: str = "local"  # local|azure_blob
    AZURE_SEARCH_API_VERSION: str = "2024-07-01"
    AZURE_SEARCH_SEMANTIC_CONFIG: str = ""
    # Per-service timeouts (seconds).
    LLM_TIMEOUT_S: int = 60
    EMBEDDING_TIMEOUT_S: int = 60
    SEARCH_TIMEOUT_S: int = 30
    DI_TIMEOUT_S: int = 120
    ML_TIMEOUT_S: int = 60
    BLOB_TIMEOUT_S: int = 60
    CONTENT_SAFETY_TIMEOUT_S: int = 10
    SPEECH_TIMEOUT_S: int = 30

    @field_validator("DEPLOYMENT_PROFILE")
    @classmethod
    def _check_profile(cls, v: str) -> str:
        if v not in ("local", "azure-dev", "azure-staging", "azure-prod"):
            raise ValueError(f"DEPLOYMENT_PROFILE must be local|azure-dev|azure-staging|azure-prod, got {v!r}")
        return v

    @field_validator("VECTOR_STORE")
    @classmethod
    def _check_vector_store(cls, v: str) -> str:
        if v not in ("auto", "pgvector", "azure_search"):
            raise ValueError(f"VECTOR_STORE must be auto|pgvector|azure_search, got {v!r}")
        return v

    @field_validator("DOCUMENT_PARSER")
    @classmethod
    def _check_parser(cls, v: str) -> str:
        if v not in ("local", "azure_di"):
            raise ValueError(f"DOCUMENT_PARSER must be local|azure_di, got {v!r}")
        return v

    @field_validator("STORAGE_PROVIDER")
    @classmethod
    def _check_storage(cls, v: str) -> str:
        if v not in ("local", "azure_blob"):
            raise ValueError(f"STORAGE_PROVIDER must be local|azure_blob, got {v!r}")
        return v

    @property
    def azure_openai_configured(self) -> bool:
        return bool(self.AZURE_OPENAI_ENDPOINT and self.AZURE_OPENAI_API_KEY
                    and self.AZURE_OPENAI_CHAT_DEPLOYMENT)

    @property
    def azure_search_configured(self) -> bool:
        return bool(self.AZURE_SEARCH_ENDPOINT and self.AZURE_SEARCH_KEY and self.AZURE_SEARCH_INDEX)

    @property
    def document_intelligence_configured(self) -> bool:
        return bool(self.AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT and self.AZURE_DOCUMENT_INTELLIGENCE_KEY)

    @property
    def blob_configured(self) -> bool:
        return bool(self.AZURE_BLOB_ACCOUNT_URL)

    @property
    def key_vault_configured(self) -> bool:
        return bool(self.AZURE_KEY_VAULT_URL)

    @property
    def content_safety_configured(self) -> bool:
        return bool(self.AZURE_CONTENT_SAFETY_ENDPOINT and self.AZURE_CONTENT_SAFETY_KEY)

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def validate_production(self) -> None:
        if self.ENV.lower() == "production" and self.SECRET_KEY == DEV_SECRET:
            raise RuntimeError("SECRET_KEY must be set explicitly in production (ENV=production)")
        if self.SECRET_KEY == DEV_SECRET:
            logger.warning("Using dev-only default SECRET_KEY; set SECRET_KEY in production")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.validate_production()
    return s


settings = get_settings()
# In-memory, session-only runtime overrides (PUT /api/v1/providers/settings).
# Never persisted to env / disk; clearly labelled session-only.
runtime_overrides: dict = {}
