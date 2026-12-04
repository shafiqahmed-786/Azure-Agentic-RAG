# Agentic RAG Studio — Backend (Enterprise Edition)

FastAPI + SQLAlchemy 2 + Pydantic v2 backend. Python 3.12.

## Run

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env  # set SECRET_KEY, LLM_PROVIDER, provider keys
uvicorn app.main:app --reload
```

Default dev DB is SQLite (`studio.db`); set `DATABASE_URL=postgresql://...`
for Postgres (+pgvector store). Default LLM provider is `mock` (deterministic,
test-only — it echoes/retrieves canned answers and uses hash embeddings).

## Tests

```bash
.venv/bin/python -m pytest platform/backend/tests -q
```

## Worker

```bash
python -m app.run_worker   # RQ + Redis; if Redis is down, ingestion runs synchronously
```

## Notes

- Passwords: bcrypt directly (hashpw/gensalt/checkpw) — passlib is NOT used
  (passlib + bcrypt 5.x breaks on `bcrypt.__about__`).
- Reranking is a deterministic local heuristic, NOT a cross-encoder; the
  cross-encoder path raises `ProviderNotConfigured` unless sentence-transformers
  is installed.
- Eval metrics are deterministic offline computations from actual strings
  (`method="deterministic-offline"` unless ragas is installed); no scores are fabricated.
- PUT `/api/v1/providers/settings` only changes in-memory session-only overrides.
- CosmosDB checkpointer is lazy/optional, activated only when `AZURE_COSMOSDB_*` are set.
