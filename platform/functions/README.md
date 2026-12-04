# Azure Functions — ingestion triggers (Agentic RAG Studio)

Python v2 model. Two triggers, one shared core (`process_bytes` in
`function_app.py`):

- **Blob trigger** (`uploads/{name}`): a file landing in Blob storage starts
  ingestion.
- **Service Bus queue trigger** (`ingestion-queue`): a queue message starts
  ingestion.

## Reuse, not duplication

Chunking/extraction are **imported from the backend**
(`app.services.chunking` / `app.services.extraction`) via `BACKEND_PATH`
(default: `../backend`). No chunking code is copied here. If the import
fails, the function logs an error and raises instead of re-implementing.

## Idempotency / retries / dead-letter

- Dedupe key: blob etag (blob trigger) or Service Bus `message_id` (queue
  trigger), recorded in a JSON file at `DEDUPE_PATH` (dev only). Production:
  replace with an Azure Table / Cosmos lookup keyed by ingestion job id.
- Failures raise so the Functions runtime retries; after
  `maxDeliveryCount` the Service Bus message dead-letters (configure
  `maxDeliveryCount` / `deadLetteringOnMessageExpiration` on the queue —
  this is Service Bus configuration, not code).
- Correlation IDs: `x-correlation-id` message property, else generated UUID,
  logged on every step.

## Run locally

```bash
cp local.settings.json.example local.settings.json  # fill placeholders
func start
```

Embedding / vector-store writes still happen in the backend worker
(`app.worker.process_document`); these triggers validate + chunk via the
shared backend code and hand off to it.
