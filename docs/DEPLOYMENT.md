# Deployment

> **Not verified by running Docker.** Docker is not available in the
> build environment, so `docker-compose.yml`, both Dockerfiles and every
> command below were written from the service contract and have **not**
> been executed here. Treat the first deployment as a validation run:
> `docker compose config` first, then `up`, then the smoke checks in
> [Smoke tests](#smoke-tests).

## Compose topology

```mermaid
flowchart TB
    Internet([Internet :3000 / :8000]) --> FE[frontend<br/>Next.js :3000]
    FE --> BE[backend<br/>FastAPI :8000]
    BE --> PG[(postgres<br/>pgvector/pgvector:pg16 :5432)]
    BE --> RD[(redis<br/>redis:7-alpine :6379)]
    WK[worker<br/>RQ — same backend image] --> PG
    WK --> RD
    BE -.-> LLM[LLM provider<br/>mock / Azure OpenAI / OpenAI / Ollama]
```

### Service table

| Service | Image / build | Port | Depends on | Volumes |
| --- | --- | --- | --- | --- |
| `postgres` | `pgvector/pgvector:pg16` | 5432 | — | `pgdata` |
| `redis` | `redis:7-alpine` | 6379 | — | `redisdata` |
| `backend` | `platform/backend/Dockerfile` | 8000 | postgres + redis (healthy) | `uploads` |
| `worker` | same backend image, `rq worker … default ingestion` | — | postgres + redis (healthy) | `uploads` |
| `frontend` | `platform/frontend/Dockerfile` | 3000 | backend | — |

No secrets are inlined in `docker-compose.yml`; all configuration comes
from `.env` (`env_file`). The backend healthcheck polls
`GET /health`; postgres uses `pg_isready`; redis uses `redis-cli ping`.

## Deploy steps (compose)

```bash
cp .env.example .env
# 1. Set SECRET_KEY: openssl rand -hex 32. Set ENV=production (the backend refuses the dev key in production).
# 2. Set DATABASE_URL/REDIS_URL only if you override the compose defaults.
# 3. Optional: LLM_PROVIDER + provider keys; TAVILY_API_KEY for web search.
docker compose config        # validate — do this first
docker compose up --build -d
docker compose exec backend alembic upgrade head   # or: make migrate
```

### Smoke tests

```bash
curl -s localhost:8000/health
# expect: {"status":"ok","provider":"mock","database":"ok","redis":"ok"}
curl -s localhost:3000/ -o /dev/null -w "%{http_code}\n"   # expect 200
# Then in the UI: register → create workspace → create KB → upload a small
# .txt → wait for status=indexed → ask a question → check citations appear.
docker compose logs -f backend worker   # watch ingestion + chat
```

## Production checklist

- [ ] `SECRET_KEY` is a fresh `openssl rand -hex 32` value, unique per
      environment, stored outside the repo (secret manager / compose
      secrets — never committed).
- [ ] `APP_ENV=production`, `APP_DEBUG=false`.
- [ ] `CORS_ORIGINS` lists only your frontend origin(s) — no `*`.
- [ ] Postgres/Redis ports (5432/6379) are **not** published publicly;
      bind them to localhost or remove the `ports:` mapping and use a
      private network.
- [ ] TLS in front of the stack (reverse proxy: Caddy / nginx / cloud
      load balancer). The compose file terminates no TLS itself.
- [ ] `pgdata`, `redisdata` and `uploads` volumes are on backed-up disk.
      Back up Postgres (`pg_dump`) on a schedule; uploads are useless
      without the database rows that reference them.
- [ ] `MAX_UPLOAD_MB` and worker replica count fit your expected
      ingestion load.
- [ ] Logs ship to your log aggregator; confirm no secrets appear
      (see [`SECURITY.md`](SECURITY.md#logging)).
- [ ] A real LLM provider is configured if answers must be production
      quality — the mock provider is a development default.
- [ ] Legacy `/invoke` etc. are intentional if exposed; otherwise put
      them behind the same auth (they are authenticated in this edition).

## Scaling notes

- **Workers:** scale ingestion by adding `worker` replicas
  (`docker compose up -d --scale worker=3`). Jobs are idempotent per
  document.
- **Backend:** stateless (JWT auth, state in Postgres/Redis) — scale
  replicas behind a load balancer once the single-container healthcheck
  story is validated.
- **Postgres:** single node in this edition. pgvector HNSW/IVFFlat
  indexes handle single-node KBs; multi-node, read replicas and
  managed Azure Database for PostgreSQL are operator decisions beyond
  this edition.
- **Redis:** single node; queue data is rebuildable by re-enqueuing
  failed ingestions.
- **No HA story is claimed** for this edition — no multi-region, no
  automatic failover. Say so in any deployment proposal.

## Azure deployment (V2 — App Service recommended, AKS optional)

> **LIVE TEST NOT PERFORMED — no Azure subscription in this build environment.** Nothing in this
> section has been deployed from here. The full, honest treatment is in
> [`AZURE_DEPLOYMENT_GUIDE.md`](AZURE_DEPLOYMENT_GUIDE.md),
> [`AZURE_APP_SERVICE.md`](AZURE_APP_SERVICE.md),
> [`AZURE_AKS.md`](AZURE_AKS.md) and
> [`CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`](CLOUD_COST_AND_DEPLOYMENT_PROFILES.md).
> **Do not provision automatically.**

- **Recommended: App Service.** Backend (Linux, Python) + frontend on App Service, Azure
  Database for PostgreSQL (pgvector) + Azure Cache for Redis, Azure OpenAI + Azure AI Search,
  secrets via Key Vault references. See `AZURE_APP_SERVICE.md`.
- **Optional: AKS.** Only for multi-service scale-out, custom networking, or GPU node pools —
  none of which this build requires. Highest cost and operational overhead. See `AZURE_AKS.md`.
- **Event-driven variant:** Blob-triggered Functions for ingestion (documentation only).
  See `AZURE_FUNCTIONS.md`.
- **CI/CD:** no pipeline exists yet (`.azure-pipelines/` is empty). See `AZURE_DEVOPS.md` for
  the target pipeline shape.
- **Verify after any deploy:** `GET /health`, then the smoke test in
  `AZURE_DEPLOYMENT_GUIDE.md`, and the frontend `/azure` page showing services as
  Configured/Healthy.

The upstream Bicep under `infra/` (`main.bicep`,
`main.parameters.json`, `infra/core/ai/cognitiveservices.bicep`) and
`azure.yaml` / `azuredeploy.bicep` at the root are **preserved as-is**
from the workshop accelerator. They provision Azure OpenAI, AI Search,
CosmosDB and related resources for the *original* architecture. They
have **not** been updated for this edition's platform (pgvector,
compose topology) and have **not** been deployed from here. If you
deploy to Azure:

1. Read `infra/README.md` and the upstream README first.
2. Expect to adapt the Bicep for the new platform (container hosting
   for backend/frontend, Azure Database for PostgreSQL Flexible Server
   with pgvector, Azure Cache for Redis) — that adaptation is **not**
   included in this edition (V2 Bicep work is owned by the infra agent).
3. Never re-create a `credentials.env` with live keys in the repo; use
   Azure Key Vault / managed identity per the upstream scripts
   (`infra/scripts/`).

## Rollback

- Code: redeploy the previous image tag / git revision; migrations are
  the only stateful step — `alembic downgrade` only on dev data, never
  as a production rollback plan without a backup.
- Data: restore from `pg_dump` + the `uploads` volume snapshot taken
  before the deploy.
