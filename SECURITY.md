# Security

This project takes security seriously. The full policy, threat model and
controls live in [`docs/SECURITY.md`](docs/SECURITY.md) — read that before
deploying.

Key facts in brief:

- **Upstream `credentials.env` was excluded from this project.** The file
  existed upstream (2,313 bytes) and contained live Azure keys
  (`AZURE_OPENAI_API_KEY`, `AZURE_SEARCH_KEY`, `AZURE_COSMOSDB_KEY`,
  `SQL_SERVER_PASSWORD`, `SERPAPI_KEY`, `BOT_SERVICE_DIRECT_LINE_SECRET`).
  Its values were **not** reproduced anywhere in this repo. If you have a
  copy, rotate every key it contained and treat it as compromised.
- **Never commit `.env` or `credentials.env`.** Both are in
  [`.gitignore`](.gitignore). Use [`.env.example`](.env.example) (placeholders
  only) as the template.
- Auth is JWT (access tokens) with bcrypt password hashing; workspaces
  enforce owner/admin/member/viewer RBAC.
- The SQL agent is read-only (`SELECT`/`WITH` only, validated before
  execution). Uploads are type- and size-validated. Outbound fetches
  (web agent, URL ingestion) go through SSRF guards. Secrets are never
  written to logs or returned in API responses.

## SAS incident (V1 notebooks) — resolved by redaction, rotation still owed

The V1 notebooks shipped with a live Azure Storage SAS token saved in cell
outputs: 98 occurrences of the same token across 4 notebooks
(`03-Quering-AOpenAI.ipynb`: 69, `06-First-RAG.ipynb`: 17,
`12-Smart_Agent.ipynb`: 11, `15-FastAPI-API.ipynb`: 1). The count was
verified against the V1 backup ZIP (read-only) and the current tree.
All 98 occurrences were replaced with the `<SAS_TOKEN_REDACTED>`
placeholder; the current tree contains 0 `sig=` occurrences and all 16
notebooks still validate with `nbformat`. The token value itself was never
reproduced anywhere in this repo.

**Rotation is still owed and was NOT verified here** (no Azure access in
the build environment, no live key check was possible). The SAS token
granted access to the upstream storage account; the account owner must
revoke/rotate it and treat anything it could read as exposed. Do not
assume redaction alone closes the incident.

## Secret scanner

`scripts/security/scan_secrets.py` is the repo's own scanner (stdlib only,
CI-runnable). It detects Azure SAS signatures, Storage/Cosmos account keys,
Azure OpenAI / AI Search keys, DB passwords in connection strings, API
tokens, JWT signing secrets, private keys, connection strings with embedded
secrets, and committed `.env` / `credentials.env` files. It parses
`*.ipynb` as JSON (cell source, outputs, metadata) while skipping base64
image blobs. It never prints a secret value — output is file path +
category + line number + redacted context only. Exit 0 = clean,
1 = critical finding, 2 = usage error.

Run it before every commit and in CI (see
`.azure-pipelines/templates/security-scan.yml`):

```bash
python scripts/security/scan_secrets.py --path . \
  --exclude 'scripts/security/test_scan_secrets.py'
```

The single exclusion is the scanner's own test file, whose `FAKE*` values
are synthetic fixtures that exist to prove detection. Full results live in
[`SECURITY_SCAN_REPORT.md`](SECURITY_SCAN_REPORT.md).

## Key Vault / managed-identity policy (Azure deployments)

- **No secret is ever stored in code, Bicep, pipeline YAML, or `.env.example`.**
  Database admin passwords are `@secure()` Bicep parameters with no default
  and are supplied at deploy time from Key Vault. Pipeline secrets arrive
  only through Key Vault variable groups.
- **Managed identity + least-privilege RBAC is the default.** App Service
  and Functions use system-assigned identities; data-plane access is by
  named role (Storage Blob Data Contributor, Search Index Data Contributor,
  Cognitive Services OpenAI User, Cosmos DB Data Contributor, Service Bus
  Data Sender, Key Vault Secrets User). No Contributor/Owner assignments.
- **Secure defaults in Bicep** (`infra/azure/`): TLS 1.2 minimum, HTTPS
  only, no public blob access, storage shared-key auth off, Cosmos
  `disableLocalAuth` on, Key Vault RBAC authorization + purge protection,
  diagnostics to Log Analytics on every resource.
- **Dev-only `SECRET_KEY`:** `platform/backend/app/config.py` ships a
  documented dev-only default. Production startup raises unless a real
  `SECRET_KEY` is set (`ENV=production` + `validate_production()`); in
  Azure it must come from Key Vault, never from a committed file.

## Rotation note

If a key was ever committed — the SAS token above, any key from the
upstream `credentials.env`, or anything the scanner flags — rotate it at
the provider, then remove it from the repo history (redacting the file is
not enough: the value stays in git history until history is rewritten).
After rotation, re-run the scanner to confirm zero critical findings.

## Reporting a vulnerability

Do **not** open a public issue for a security vulnerability. Contact the
project maintainer privately with: a description, affected file paths and
version, steps to reproduce, and impact if known. For vulnerabilities in the
**upstream Microsoft code** preserved under `common/`, `apps/` and `infra/`,
follow Microsoft's process instead: report to the Microsoft Security
Response Center at <https://msrc.microsoft.com/create-report> or by email
to <secure@microsoft.com>. That upstream reporting guidance is reproduced
in full in `docs/SECURITY.md`.
