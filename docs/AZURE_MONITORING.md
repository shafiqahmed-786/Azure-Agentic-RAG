# Azure Monitoring — Agentic RAG Studio V2

> Status (2026-12-04): **Implemented, live test not performed.** OpenTelemetry setup with an
> Azure Monitor exporter (used only when the connection string is set) and a stdlib-only
> in-memory tracer fallback. **LIVE TEST NOT PERFORMED — no Azure subscription in this build
> environment.**

## What is implemented vs not

| Capability | Status |
| --- | --- |
| Application Insights / Azure Monitor ingestion | Implemented (`telemetry.py`, exporter used only when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set) |
| OpenTelemetry instrumentation | Implemented (`setup_telemetry()`; console/no-op when unconfigured) |
| Secret redaction in spans | Implemented (`redact()` strips document contents, passwords, keys, tokens, prompt bodies) |
| Log shipping to Log Analytics | **Not implemented** as a separate sink (Application Insights is the sink) |
| Alerts / dashboards | **Not implemented** (defined as targets below) |
| Local observability (implemented) | Structured logs to stdout, `GET /health`, per-agent latency + token tracing in chat responses, analytics dashboard (`/analytics`) |

The platform already emits the signals that monitoring needs — request latency, agent-run latency,
token counts, ingestion job status, error rates — but today they live in the local database and
stdout. Azure Monitor is the documented sink for them in production, not a new data source.

## Observability diagram (target shape)

```mermaid
flowchart LR
    API[FastAPI backend] --> OTEL[OpenTelemetry SDK<br/>traces + metrics]
    FE[Next.js frontend] --> OTEL
    WK[RQ worker] --> OTEL
    OTEL --> APPINS[Application Insights]
    APPINS --> LA[(Log Analytics workspace)]
    LA --> DASH[Dashboards<br/>latency / errors / tokens]
    LA --> ALERT[Alerts<br/>error rate / p95 latency<br/>ingestion failures]
    ALERT --> OPS[On-call / email]
    API --> HEALTH[GET /health<br/>App Service probe]
```

## Source files

- `platform/backend/app/services/telemetry.py` — `setup_telemetry()` (returns a mode:
  `azure_monitor` | `otel` | `noop`), `redact()`, stdlib-only in-memory tracer fallback when
  `opentelemetry` is not installed, so the app and tests never crash on a missing optional
  dependency. Span attributes contain safe metadata only (counts, latencies, ids) — never
  prompt/response bodies or secrets; tests prove a secret string never appears in exported
  span attributes.
- Health wiring: `platform/backend/app/routers/providers.py` (`/azure-health`, key `monitor`;
  note: the backend reports `healthy: true` for mode `noop` — unconfigured telemetry is
  healthy-by-absence, not a failure).
- Local telemetry in use: `platform/backend/app/main.py` (logging), `platform/backend/app/services/analytics.py`,
  `platform/backend/app/routers/analytics.py`, `platform/frontend/src/app/(app)/analytics/`.
- Chat tracing already returned by the API: `trace_id`, per-agent `latency_ms`, `tokens_used`
  (`platform/backend/app/routers/chat.py`, `src/lib/types.ts` `AgentRunSummary`).

## Config vars

| Variable | Purpose |
| --- | --- |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | Application Insights connection string — when set, the Azure Monitor exporter is used; when empty, console/no-op telemetry |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | If exporting via OTLP instead of the Azure exporter (target) |

## Auth mechanism

Connection-string ingestion for Application Insights (the standard path) or managed identity via
the Azure Monitor exporter. The connection string is a secret — Key Vault, never committed.

## Operations

- Instrument the backend with `setup_telemetry()` at startup (already wired); the Azure Monitor
  exporter activates only when the connection string is set, and auto-instrumentation covers
  FastAPI + `httpx`, so Azure OpenAI / AI Search calls appear as dependencies.
- Dashboards: p95 chat latency, error rate by route, ingestion job failure rate, token usage by
  workspace, Azure OpenAI dependency latency/failures.
- Alerts: error rate > 5% over 15 min; p95 chat latency > 30 s; ingestion failures > 0 in 1 h;
  health endpoint down 5 min. Alert on symptoms users feel, not on every log line.
- Retention: 30 days interactive, longer in the Log Analytics workspace only if the cost is
  justified — see `docs/CLOUD_COST_AND_DEPLOYMENT_PROFILES.md`.

## Tests

- Mocked tests only (`platform/backend/tests/`): the exporter is a no-op when unconfigured (local
  runs must not fail without a connection string), and the redaction test proves secrets never
  appear in span attributes. Gated live tests per `docs/TESTING.md` have not been run.

## Infra module

- None in V2. An Application Insights + Log Analytics module (`Microsoft.Insights/components`,
  `Microsoft.OperationalInsights/workspaces`) would be new Bicep. Do not provision automatically.

## Live-test status

**LIVE TEST NOT PERFORMED — no Azure subscription in build env.** No telemetry has left this
build environment.

## Limitations

- No dashboards or alerts are defined yet — telemetry flows, but nobody is paged when ingestion
  fails in production.
- The local analytics dashboard is not a substitute for alerting.
- OpenTelemetry auto-instrumentation can add latency and cardinality; sample aggressively
  (e.g. 10–25% of traces) in production.
- The health endpoint reports `healthy: true` for unconfigured telemetry (mode `noop`) — do not
  read that as "monitoring is active".

## Exact commands

```bash
# Confirm the telemetry integration exists
grep -n "def setup_telemetry\|def redact" platform/backend/app/services/telemetry.py

# Local signals that already exist (use these until Azure Monitor lands)
curl -s http://localhost:8000/health
# Analytics: open http://localhost:3000/analytics after a chat run

# Enable Azure Monitor export (platform/backend/.env)
# APPLICATIONINSIGHTS_CONNECTION_STRING=<from the Application Insights resource>
```
