# Azure Data Services — Agentic RAG Studio V2

> Status (2026-12-04): **Mixed — Cosmos DB and Azure SQL both have adapters; managed
> Postgres/Redis are documented deployment targets.** **LIVE TEST NOT PERFORMED — no Azure
> subscription in this build environment.**

## What is implemented vs not

| Service | Status |
| --- | --- |
| Cosmos DB (LangGraph checkpointer + metadata mirror) | Implemented (lazy adapters), live test not performed |
| Azure SQL (structured data / SQL agent) | Implemented (read-only data source), live test not performed |
| Azure Database for PostgreSQL + pgvector (app DB + vectors) | **Not implemented as an Azure deployment** — local Postgres is the implemented default; the Azure managed service is the documented production target |
| Azure Cache for Redis | **Not implemented as an Azure deployment** — local Redis is the implemented default |

The local defaults are real and tested: PostgreSQL 16 + pgvector holds application data and
vectors, Redis 7 backs the RQ queue. The Azure managed equivalents are drop-in replacements at
the connection-string level — no code change — which is why they are "documentation only" rather
than "not implemented" in the code sense.

## Source files

- Cosmos DB adapter: `platform/backend/app/agents/cosmos_checkpointer.py` (`cosmos_configured()`,
  `get_cosmos_checkpointer()`), reusing upstream `common/cosmosdb_checkpointer.py`
  (`AsyncCosmosDBSaver`); plus the workspace-aware data-access layer
  `platform/backend/app/services/cosmos.py` (`cosmos_health()`), which stores LangGraph
  conversation checkpoints + a conversation metadata mirror — never chunk embeddings or
  document content, which stay in Postgres / the vector store. The real `azure-cosmos` client
  is imported lazily; tests inject a fake container-like object.
- Azure SQL data source: `platform/backend/app/services/azure_sql.py`
  (`AzureSQLDataSource`, `azure_sql_health()`), wired into `/azure-health` (key `azure_sql`).
- SQL agent (local Postgres): `platform/backend/app/services/sql_safety.py`,
  `platform/backend/app/agents/` (SQL agent), `platform/backend/app/services/csv_agent.py`.
- Database layer: `platform/backend/app/database.py`, `platform/backend/app/models.py`,
  `platform/backend/alembic/`.
- Config: `platform/backend/app/config.py` (`DATABASE_URL`, `REDIS_URL`, `AZURE_COSMOSDB_*`,
  `AZURE_SQL_CONNECTION_STRING`, `AZURE_SQL_TIMEOUT_S`).

## Config vars

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | e.g. `postgresql://user:pass@host:5432/db` — local or Azure Database for PostgreSQL |
| `REDIS_URL` | e.g. `redis://localhost:6379/0` — local or Azure Cache for Redis |
| `AZURE_COSMOSDB_ENDPOINT` / `AZURE_COSMOSDB_KEY` / `AZURE_COSMOSDB_NAME` / `AZURE_COSMOSDB_CONTAINER_NAME` | Cosmos DB checkpointer (all four required) |
| `AZURE_SQL_CONNECTION_STRING` | Azure SQL connection string (SQLAlchemy URL; pyodbc/ODBC driver only needed when the URL uses it) |
| `AZURE_SQL_TIMEOUT_S` | Query timeout, default 30 |

## Auth mechanism

- **Postgres / Redis:** connection strings from env. For Azure Database for PostgreSQL, prefer
  Entra ID auth / managed identity over passwords in production; for Redis, use the access key via
  Key Vault (see `docs/AZURE_KEY_VAULT.md`).
- **Cosmos DB:** account key from env, passed to `AsyncCosmosDBSaver` only when all four vars are
  set; `azure-cosmos` is never imported at module import time, so the backend starts cleanly
  without it. Managed identity / RBAC (`Cosmos DB Built-in Data Contributor`) is the target.
- **Azure SQL:** read-only by construction — every query passes through the existing SQL safety
  layer (`sql_safety.py` — single `SELECT`/`WITH`, forbidden keywords rejected, optional table
  allowlist), with a timeout and row limit enforced and every executed query appended to an
  in-memory audit log (query text, row count, duration, timestamp — never the connection
  string). An engine can be injected for tests. Auth: connection string from env (Key Vault
  via `resolve_secret` when configured); Entra ID auth is the target for production.

## Operations

- **Cosmos DB:** the checkpointer persists LangGraph conversation/thread state. It activates only
  when fully configured; otherwise the graph runs without durable checkpointing (in-memory only).
  Verify activation via the agent trace / logs — there is no UI indicator yet.
- **Postgres on Azure:** provision Azure Database for PostgreSQL Flexible Server, enable the
  `vector` extension, run `alembic upgrade head`, and point `DATABASE_URL` at it. pgvector
  extension availability varies by region/server version — verify before committing.
- **Redis on Azure:** Azure Cache for Redis, Basic tier for dev, Standard for production
  (persistence/replication). Point `REDIS_URL` at it; the RQ worker is unchanged.
- **Azure SQL:** point `AZURE_SQL_CONNECTION_STRING` at the database; the SQL agent's
  read-only rules apply unchanged. Note the dialect: the local SQL agent's queries were written
  against Postgres — verify each query against SQL Server dialect (T-SQL) before relying on it;
  the safety layer validates statement shape, not dialect.

## Tests

- Local Postgres/Redis paths: covered by the backend suite (`platform/backend/tests/`,
  `test_sql_safety.py`, `test_retrieval.py`, etc.).
- Cosmos DB: mocked/contract only; no live Cosmos DB test has run. The lazy import means the
  "unconfigured" path is testable without the SDK installed. The adapter accepts an injectable
  fake container, so tests do not need a live account.
- Azure SQL: mocked engine injection; no live Azure SQL test has run.

## Infra module

- Upstream Bicep provisions Cosmos DB and SQL Server via `azuredeploy.bicep` (module `infra` in
  `infra/main.bicep`; outputs `cosmosDBAccountName`, `SQLServerName`, `SQLDatabaseName`). Preserved,
  not V2-validated. No V2 module exists for Azure Database for PostgreSQL or Azure Cache for Redis.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No Cosmos DB, Azure SQL,
managed Postgres, or managed Redis instance was created or contacted.

## Limitations

- Cosmos DB adapter is thin and lazy: if `azure-cosmos` is not installed, configuration alone does
  not activate it — the error surfaces only when the checkpointer is requested.
- No durable checkpointing by default (Cosmos DB unconfigured in local/dev).
- Azure SQL dialect: the safety layer validates statement shape, not T-SQL dialect — verify
  queries against SQL Server before relying on them.
- Managed Postgres pgvector support must be verified per region/version.

## Exact commands

```bash
# Local (implemented defaults)
docker compose up --build   # Postgres + Redis + backend + worker + frontend
# or without Docker:
# alembic upgrade head && uvicorn app.main:app --port 8000

# Check Cosmos DB configuration state
cd platform/backend && python -c "from app.agents.cosmos_checkpointer import cosmos_configured; print(cosmos_configured())"

# Azure targets (only after infra review; do not run speculatively)
# az postgres flexible-server create --name <pg> --resource-group <rg> --version 16
# az postgres flexible-server parameter set --name azure.extensions --value vector ...
# az redis create --name <redis> --resource-group <rg> --sku Basic --vm-size c0
```
