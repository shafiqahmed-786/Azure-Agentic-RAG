# Security Scan Report — Agentic RAG Studio (Enterprise Azure Edition)

Date: 2026-12-04. Scanner: `scripts/security/scan_secrets.py` (stdlib-only,
CI-runnable; tests: `scripts/security/test_scan_secrets.py`, 17 passed).
Scope: the whole project tree (226 files, excluding `.git/` etc. — see the
scanner's skip list). The scanner never prints a secret value; this report
contains no secret values either — only paths, categories, line numbers and
counts.

## Headline result

| Scan | Critical | Warning | Exit |
|---|---|---|---|
| Full tree, CI exclusion (`--exclude 'scripts/security/test_scan_secrets.py'`) | **0** | 3 | 0 |
| Full tree, no exclusion | 12 | 7 | 1 |

The 12 critical findings in the no-exclusion run are **all** in the
scanner's own test file (`scripts/security/test_scan_secrets.py`), whose
`FAKE*` values are synthetic fixtures that exist to prove detection. The
scanner's test suite asserts those exact patterns are detected in temp
directories, so the exclusion is scoped to one documented file — it is not
a blind spot in the detector. CI runs with that single exclusion (see
`.azure-pipelines/templates/security-scan.yml`).

## Findings by category (no-exclusion run, 19 total)

| Category | Severity | Count | Where |
|---|---|---|---|
| `azure_sas` | critical | 1 | scanner test fixtures |
| `azure_storage_key` | critical | 1 | scanner test fixtures |
| `azure_openai_key` | critical | 1 | scanner test fixtures |
| `azure_search_key` | critical | 1 | scanner test fixtures |
| `api_token` | critical | 1 | scanner test fixtures |
| `private_key` | critical | 1 | scanner test fixtures |
| `jwt_secret` | critical | 3 | scanner test fixtures |
| `db_password` | critical | 3 | scanner test fixtures |
| `db_password_local_dev` | warning | 5 | 2 in tree (below) + 3 in scanner test fixtures |
| `jwt_secret` | warning | 2 | 1 in tree (below) + 1 in scanner test fixtures |
| `azure_sas` / `azure_storage_key` / `azure_openai_key` / `azure_search_key` / `cosmos_key` / `private_key` / `committed_env` / `connection_string` | — | **0 in the real tree** | — |

Zero real findings in every Azure-secret category. No committed `.env`
file, no `credentials.env` anywhere in the tree.

## The three warnings in the real tree (all non-critical, all explained)

1. `platform/backend/app/config.py:18` — `jwt_secret` (warning).
   `SECRET_KEY` defaults to the known dev-only `DEV_SECRET`. This is
   deliberate and guarded: `validate_production()` raises at startup when
   `ENV=production` and the dev default is still set, and logs a warning
   otherwise. In Azure the value must come from Key Vault. No action in
   this repo beyond the existing guard.
2. `docs/AZURE_DATA_SERVICES.md:43` — `db_password_local_dev` (warning).
   A documentation example database URL using the textbook placeholder
   password `pass` (user `user`, host `host`). Not a credential. Left
   as-is (docs agent's file); the scanner downgrades textbook placeholder
   passwords to warnings.
3. `platform/backend/tests/test_azure_telemetry_health.py:28` —
   `db_password_local_dev` (warning). A redaction test whose fixture
   string contains the canonical joke password `hunter2` to prove the
   telemetry redactor strips it (the test asserts it never appears in
   output). Not a credential. Left as-is (backend agent's test).

## The SAS story — verified, 98 → 0

The V1 notebooks shipped with a live Azure Storage SAS token saved in cell
outputs: **98 occurrences of the same token** across 4 notebooks.

| Notebook | V1 occurrences (`sig=`) | Now (`<SAS_TOKEN_REDACTED>`) |
|---|---|---|
| `03-Quering-AOpenAI.ipynb` | 69 | 69 |
| `06-First-RAG.ipynb` | 17 | 17 |
| `12-Smart_Agent.ipynb` | 11 | 11 |
| `15-FastAPI-API.ipynb` | 1 | 1 |
| **Total** | **98** | **98** |

Verification performed for this report (2026-12-04):

- V1 backup ZIP (`../backups/Agentic-RAG-Studio-Enterprise-Edition-v1.zip`,
  read-only, never modified): `grep -o 'sig='` over the notebook entries
  counts **98** (69 + 17 + 11 + 1, same distribution).
- Current tree: `grep -r -o 'sig=' notebooks/` counts **0**; the same four
  notebooks contain **98** `<SAS_TOKEN_REDACTED>` placeholders.
- All **16** notebooks validate with `nbformat` (`nbformat.read` +
  `nbformat.validate`, no errors) — redaction did not break notebook
  structure. The remaining `load_dotenv("credentials.env")` calls (14
  notebooks) are filename references in source cells, not secrets: they
  load a file that does not exist in this repo.
- `credentials.env` is excluded: **0** files with that name in the tree,
  and it is in `.gitignore`. Its V1 contents were never reproduced here.

## What was fixed during this scan

- One scanner false positive, fixed in the scanner (not by editing app
  code): `hashed_password=get_password_hash(payload.password)` in
  `platform/backend/app/routers/auth.py` was first flagged as
  `db_password`. The password pattern now requires a real connection-string
  context (word boundary before `Password=`, code references such as
  function calls and attribute access excluded). Regression test added.
- Textbook placeholder passwords (`pass`, `hunter2`, `password`, …) are now
  warnings, not critical findings, with a dedicated test.
- The scanner's dev-default handling was fixed: the known dev-only
  `SECRET_KEY` value contains the substring `change-me`, which the
  placeholder filter swallowed before the dev-default branch could see it.
  The dev-default check now runs first.

No application, notebook, or Bicep file was edited to silence a finding.
The only files changed for scanner reasons are the scanner and its tests.

## What was NOT verified

- **No live key rotation verification.** The SAS token was redacted, but
  rotation/revocation at the Azure provider was not checked — this VM has
  no Azure CLI, no Azure credentials, and no subscription. The account
  owner must revoke/rotate the SAS token and treat anything it could read
  as exposed. The same applies to every key in the upstream
  `credentials.env`: rotate them all and treat them as compromised.
- **No live deployment or service connection.** No resource was deployed
  and no Azure service was contacted. Bicep was validated structurally
  only (see `infra/azure/README.md`); `az bicep build` was not run because
  the Azure CLI is not installed here.
- **History is not clean by redaction alone.** If the V1 tree (with the
  live SAS token) was ever pushed to a remote, the token remains in git
  history until history is rewritten. Redacting the working tree does not
  remove it from past commits.

## Reproducing this report

```bash
# Scanner tests (needs pytest; system python has none — use a venv)
python3 -m venv /tmp/scan-venv && /tmp/scan-venv/bin/pip install -q pytest
/tmp/scan-venv/bin/python -m pytest scripts/security/test_scan_secrets.py -q
# Expected: 17 passed

# Full-tree scan (the CI command)
python scripts/security/scan_secrets.py --path . \
  --exclude 'scripts/security/test_scan_secrets.py'
# Expected: 0 critical, 3 warnings, exit 0

# Notebook verification
python3 -c "import nbformat, glob; [nbformat.validate(nbformat.read(p, as_version=4)) for p in sorted(glob.glob('notebooks/*.ipynb'))]; print('all notebooks valid')"
grep -r -o 'sig=' notebooks/ | wc -l   # expected: 0
grep -r -o '<SAS_TOKEN_REDACTED>' notebooks/ | wc -l  # expected: 98
```
