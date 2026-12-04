# Security

> Companion to the root [`SECURITY.md`](../SECURITY.md) (short pointer +
> reporting note). This document is the full policy for this edition.
> The upstream Microsoft security policy is preserved verbatim in the
> appendix at the end of this file.

## The `credentials.env` exclusion

The upstream repository contained a file `credentials.env` (2,313 bytes)
holding live Azure credentials, including `AZURE_OPENAI_API_KEY`,
`AZURE_SEARCH_KEY`, `AZURE_COSMOSDB_KEY`, `SQL_SERVER_PASSWORD`,
`SERPAPI_KEY` and `BOT_SERVICE_DIRECT_LINE_SECRET`. That file was
**excluded from this project and its values are not reproduced anywhere
in this repo** — not in docs, not in `.env.example`, not in code.

If you hold a copy of the upstream `credentials.env`:

1. Treat every key in it as **compromised** and rotate it in Azure /
   with the vendor.
2. Do not copy it into this project. Use `.env` (git-ignored) with
   values from your own secret manager.
3. Do not commit the rotation itself — key values never belong in git.

`.env` and `credentials.env` are both in [`.gitignore`](../.gitignore);
`.env.example` contains placeholder values only.

## SAS token incident — notebooks (fixed in V2, 2026-12-04)

In V2, a scan found **98 leaked SAS tokens** in the saved outputs of the preserved upstream
notebooks (`grep -o "sig=" notebooks/*.ipynb` = 98: 03-Quering-AOpenAI 69, 06-First-RAG 17,
12-Smart_Agent 11, 15-FastAPI-API 1; the other 12 notebooks 0). All 98 were the same token on
`blobstoragefkvar3zbfnzai.blob.core.windows.net`, embedded in blob URLs inside HTML/Markdown/text
cell outputs. The source cells were already clean — the leak was in executed outputs only.

Fix (coordinator, 2026-12-04): every `sig=...` value was replaced with `<SAS_TOKEN_REDACTED>`
using a delimiter-safe regex. An earlier redaction pass had a bug (the URL regex consumed
markdown `)` / `[[n]]` delimiters, losing 6 links in notebook 03 and 5 in 12); the notebooks
were restored from upstream and re-redacted. Final verification: **98 → 0 `sig=` occurrences,
98 placeholders, 0 `sv=` / `se=` remnants**, blob URLs preserved (119/119 in 03, 16/16 in 06,
11/11 in 12, 1/1 in 15), paren/`](/` counts unchanged, all 16 notebooks validate with
`nbformat.read`, cell counts unchanged.

What this means going forward:

1. **Treat the token as compromised.** Redaction removes it from this repo; it does not un-leak
   it. If the token was ever real or shared, rotate it in Azure (and invalidate the underlying
   stored-access policy if one was used).
2. **Never commit SAS tokens.** Any new SAS usage must be short-lived, container-scoped, and
   generated server-side — never pasted into a notebook, doc, or config file. See
   [`AZURE_STORAGE.md`](AZURE_STORAGE.md).
3. **Notebook outputs are a secret-leak surface.** Executed notebooks must be re-scanned before
   commit; the secret scanner (`scripts/security/scan_secrets.py`) covers `notebooks/`. Clear
   outputs (`jupyter nbconvert --clear-output`) before committing a re-executed notebook.
4. The V1 report's claim of a clean secret scan was wrong and is corrected here and in
   `IMPLEMENTATION_PROGRESS.md` — do not repeat it.

## Secrets handling

- Configuration comes from environment variables only (`.env` locally,
  secret manager / compose secrets in production). No secrets in code,
  docs, logs or API responses.
- `SECRET_KEY` signs JWTs. Generate per environment with
  `openssl rand -hex 32`. Rotating it invalidates all sessions — that
  is expected and is the recovery step if it leaks.
- Provider keys (`AZURE_OPENAI_API_KEY`, `OPENAI_API_KEY`,
  `TAVILY_API_KEY`, …) are read at startup, never returned by any API
  (including `GET /api/v1/providers`, which returns only
  `configured: true/false`), and never logged.
- The legacy upstream code under `common/` and `apps/` still calls
  `load_dotenv("credentials.env")` in places (e.g. the commented-out
  block in `apps/backend/fastapi/app/server.py`). That code is preserved
  as-is and is **not** the deployed path; the new backend loads `.env`
  only. Do not "fix" this by re-creating `credentials.env`.

## Authentication & sessions

- Passwords: bcrypt-hashed (`password_hash` column). Plaintext passwords
  are never stored, logged or returned. Minimum length 8 (planned).
- JWT: HS256 access tokens (`ACCESS_TOKEN_EXPIRE_MINUTES`, default 60)
  + refresh tokens (default 7 days). Tokens are validated on every
  `/api/v1` route except auth and health.
- The frontend keeps the access token and refresh token in
  `localStorage` (verified: `platform/frontend/src/lib/api.ts`,
  keys `ars_token` + refresh key). This is a known trade-off: any XSS
  vulnerability would expose the tokens, whereas an httpOnly cookie
  would not. It is recorded here as implemented, not as recommended —
  moving tokens to httpOnly cookies is a hardening item for a future
  release, and the frontend must not render untrusted HTML (it renders
  Markdown via `react-markdown`) to keep the XSS surface small.
- Deactivated users (`is_active = false`) cannot log in; existing
  tokens are rejected once the user row is checked (planned — a token
  revocation list is out of scope for this edition; short access-token
  expiry bounds the window).

## RBAC

Per-workspace roles, enforced server-side on every route (the frontend
hiding a button is not a control):

| Role | Can |
| --- | --- |
| `owner` | Everything, including delete workspace and manage owners |
| `admin` | Manage members/roles, KBs, settings; cannot delete the workspace |
| `member` | Create KBs, upload, chat, run evaluations |
| `viewer` | Read-only: view KBs, conversations, analytics |

Cross-workspace access is denied by default: every query is scoped by
`workspace_id` from the URL/body **and** the caller's membership.
Object-level checks (document/KB/conversation belongs to a workspace
the caller can access) are enforced in the service layer, not only in
the route.

## SQL agent read-only validation

The SQL agent may only execute read-only statements:

1. Strip leading comments/whitespace; the statement must begin with
   `SELECT` or `WITH` (case-insensitive).
2. Reject multi-statement input (any `;` followed by non-whitespace).
3. Reject keywords outside the read-only set: `INSERT`, `UPDATE`,
   `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `GRANT`, `REVOKE`,
   `EXEC`, `xp_`, `sp_` (planned list — the implementation must block
   at least these).
4. Execute against a **read-only database connection/role** as a
   second layer — validation is not the only defence.
5. Row cap on results (planned default 1000) so a `SELECT *` cannot
   dump a table into the prompt.

## SSRF guards

Outbound fetches (Web agent page fetches, URL ingestion if enabled)
must:

- Resolve the hostname and reject private/loopback/link-local/reserved
  IP ranges (including DNS-rebinding: resolve, then validate the
  resolved address, then connect to the validated address).
- Allow only `http`/`https`, reject redirects to private addresses,
  enforce a response-size cap and a short timeout (planned defaults:
  10 s, 5 MB).
- Never fetch `file://`, `gopher://`, or cloud metadata endpoints
  (`169.254.169.254`).

## Upload validation

- Extension allow-list: `.pdf, .csv, .txt, .md, .json, .docx`
  (`ALLOWED_UPLOAD_EXTENSIONS`); size cap `MAX_UPLOAD_MB` (default 50).
- Content is sniffed (magic bytes), not trusted from the filename or
  the client-sent MIME type. Mismatches are rejected `415`.
- Uploaded files are stored outside the web root, under `UPLOAD_DIR`,
  with random internal names; the original filename is metadata only
  and is never used as a path.
- Filenames are sanitised on download; path traversal (`../`) is
  rejected.
- Parsing runs in the worker, not in the request handler, so a
  malicious file cannot block the API.

## API & platform hardening (planned, per contract)

- CORS: allow-list from `CORS_ORIGINS` only; no `*` with credentials.
  (Upstream FastAPI used `allow_origins=["*"]` — that is **not**
  carried into this edition.)
- Rate limiting on auth endpoints (login/register) — planned; the exact
  limits are an operator decision and are not specified here.
- Request-body size limits on JSON endpoints; `413` above the cap.
- Error responses are user-safe: `{ "detail": "..." }` with no stack
  traces, file paths or SQL. Full tracebacks go to server logs only.
- Dependency hygiene: pin versions in `requirements.txt` /
  `package-lock.json`; review upstream LangChain/LangGraph pins before
  upgrading (upstream pins are loose in `common/requirements.txt`).

## Logging

- Log to stdout, `LOG_LEVEL` controlled. Log user ids, workspace ids,
  route names and latencies.
- **Never log:** passwords, tokens, API keys, full prompts containing
  secrets, or uploaded file contents. `LOG_AUTH_DEBUG` exists for
  local auth debugging only and must be `false` in production.
- Analytics events (`analytics_events`) store aggregates and ids, not
  message contents, unless the operator explicitly opts in (not
  specified in this edition — default is no message content).

## Data & privacy

- No PII is collected beyond email/display name for accounts.
- Users must not upload documents they are not entitled to process;
  this edition ships **no PII redaction** in ingestion — that is a
  stated limitation, not an oversight to assume away.
- Deleting a workspace cascades (users, KBs, documents, chunks,
  conversations, runs). Operators needing retention must back up first.
- Uploads live on the `uploads` volume; back them up with the database.

## Reporting a vulnerability (this edition)

Do **not** open a public issue. Contact the project maintainer privately
with: description, affected file paths and version, steps to reproduce,
and impact if known. Expect an acknowledgement; if none arrives, follow
up once before any disclosure.

## Appendix — upstream Microsoft security policy (preserved verbatim)

The text below is the upstream repository's `docs/SECURITY.md`
(Microsoft Security MD v0.0.8), preserved verbatim. It applies to the
upstream Microsoft-owned code preserved under `common/`, `apps/` and
`infra/`.

<!-- BEGIN MICROSOFT SECURITY.MD V0.0.8 BLOCK -->

## Security

Microsoft takes the security of our software products and services seriously, which includes all source code repositories managed through our GitHub organizations, which include [Microsoft](https://github.com/microsoft), [Azure](https://github.com/Azure), [DotNet](https://github.com/dotnet), [AspNet](https://github.com/aspnet), [Xamarin](https://github.com/xamarin), and [our GitHub organizations](https://opensource.microsoft.com/).

If you believe you have found a security vulnerability in any Microsoft-owned repository that meets [Microsoft's definition of a security vulnerability](https://aka.ms/opensource/security/definition), please report it to us as described below.

## Reporting Security Issues

**Please do not report security vulnerabilities through public GitHub issues.**

Instead, please report them to the Microsoft Security Response Center (MSRC) at [https://msrc.microsoft.com/create-report](https://aka.ms/opensource/security/create-report).

If you prefer to submit without logging in, send email to [secure@microsoft.com](mailto:secure@microsoft.com).  If possible, encrypt your message with our PGP key; please download it from the [Microsoft Security Response Center PGP Key page](https://aka.ms/opensource/security/pgpkey).

You should receive a response within 24 hours. If for some reason you do not, please follow up via email to ensure we received your original message. Additional information can be found at [microsoft.com/msrc](https://aka.ms/opensource/security/msrc).

Please include the requested information listed below (as much as you can provide) to help us better understand the nature and scope of the possible issue:

  * Type of issue (e.g. buffer overflow, SQL injection, cross-site scripting, etc.)
  * Full paths of source file(s) related to the manifestation of the issue
  * The location of the affected source code (tag/branch/commit or direct URL)
  * Any special configuration required to reproduce the issue
  * Step-by-step instructions to reproduce the issue
  * Proof-of-concept or exploit code (if possible)
  * Impact of the issue, including how an attacker might exploit the issue

This information will help us triage your report more quickly.

If you are reporting for a bug bounty, more complete reports can contribute to a higher bounty award. Please visit our [Microsoft Bug Bounty Program](https://aka.ms/opensource/security/bounty) page for more details about our active programs.

## Preferred Languages

We prefer all communications to be in English.

## Policy

Microsoft follows the principle of [Coordinated Vulnerability Disclosure](https://aka.ms/opensource/security/cvd).

<!-- END MICROSOFT SECURITY.MD BLOCK -->
