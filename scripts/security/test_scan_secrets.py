"""Tests for scripts/security/scan_secrets.py.

All secret-looking values here are clearly synthetic (FAKE... / TEST...):
they exist only to prove the scanner detects realistic patterns, and the
tests assert the scanner's output NEVER contains them.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import scan_secrets  # noqa: E402

FAKE_SAS = "sig=FAKEs3cr3tT0k3nValue1234567890abcdefgh"
FAKE_STORAGE_KEY = "AccountKey=FAKEaBcDeFgHiJkLmNoPqRsTuVwXyZ0123456789+/AbCdEfGhIjKlMnOpQrStUvWxYz0123456789+/AB=="
FAKE_OPENAI_KEY = "AZURE_OPENAI_API_KEY=FAKEa1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8"
FAKE_SEARCH_KEY = "AZURE_SEARCH_KEY=FAKE0123456789abcdef0123456789abcdef"
FAKE_BEARER = "Bearer FAKEt0k3nValue1234567890abcdefghij"
FAKE_PRIVATE_KEY = "-----BEGIN RSA PRIVATE KEY-----\nFAKEkeymaterial\n-----END RSA PRIVATE KEY-----"


def run_scanner(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "scan_secrets.py"),
         *args],
        cwd=cwd, capture_output=True, text=True, check=False,
    )


def test_sas_detected(tmp_path: Path):
    f = tmp_path / "note.txt"
    f.write_text(f"https://example.blob.core.windows.net/c/x?sv=2020-08-04&{FAKE_SAS}\n")
    findings = scan_secrets.scan_tree(tmp_path)
    assert any(x.category == "azure_sas" and x.severity == "critical" for x in findings)
    assert FAKE_SAS not in json.dumps([x.as_dict() for x in findings])


def test_storage_key_detected(tmp_path: Path):
    f = tmp_path / "conn.txt"
    f.write_text("DefaultEndpointsProtocol=https;AccountName=FAKEacct;"
                 f"{FAKE_STORAGE_KEY};EndpointSuffix=core.windows.net\n")
    findings = scan_secrets.scan_tree(tmp_path)
    assert any(x.category == "azure_storage_key" for x in findings)


def test_listkeys_template_not_flagged(tmp_path: Path):
    # Upstream Bicep/ARM pattern: listKeys() at deploy time, no embedded key.
    f = tmp_path / "deploy.bicep"
    f.write_text("output c string = 'AccountEndpoint=${x};AccountKey=${listKeys(y).keys[0].value}'\n")
    findings = scan_secrets.scan_tree(tmp_path)
    assert findings == []


def test_named_keys_detected(tmp_path: Path):
    f = tmp_path / "keys.env"
    f.write_text(f"{FAKE_OPENAI_KEY}\n{FAKE_SEARCH_KEY}\n")
    findings = scan_secrets.scan_tree(tmp_path)
    cats = {x.category for x in findings}
    assert "azure_openai_key" in cats
    assert "azure_search_key" in cats


def test_bearer_and_private_key_detected(tmp_path: Path):
    f = tmp_path / "auth.py"
    f.write_text(f'headers = {{"Authorization": "{FAKE_BEARER}"}}\n{FAKE_PRIVATE_KEY}\n')
    findings = scan_secrets.scan_tree(tmp_path)
    cats = {x.category for x in findings}
    assert "api_token" in cats
    assert "private_key" in cats


def test_jwt_secret_critical_but_dev_default_is_warning(tmp_path: Path):
    f = tmp_path / "config.py"
    f.write_text('SECRET_KEY = "FAKEjwt-signing-secret-value-123456"\n')
    findings = scan_secrets.scan_tree(tmp_path)
    assert any(x.category == "jwt_secret" and x.severity == "critical" for x in findings)

    f.write_text(f'SECRET_KEY = "{scan_secrets.DEV_SECRET_VALUE}"\n')
    findings = scan_secrets.scan_tree(tmp_path)
    assert any(x.category == "jwt_secret" and x.severity == "warning" for x in findings)
    assert not any(x.category == "jwt_secret" and x.severity == "critical" for x in findings)


def test_placeholders_not_flagged(tmp_path: Path):
    f = tmp_path / ".env.example"
    f.write_text(
        "SECRET_KEY=change-me-in-production-use-openssl-rand-hex-32\n"
        "AZURE_OPENAI_API_KEY=<REDACTED>\n"
        "AZURE_SEARCH_KEY=your-key-here\n"
        "POSTGRES_PASSWORD=change-me-for-any-shared-host\n"
        "DATABASE_URL=postgresql+psycopg://rag:${POSTGRES_PASSWORD:-rag}@postgres:5432/ragstudio\n"
        "https://example.blob.core.windows.net/c/x?sv=2020-08-04&sig=<SAS_TOKEN_REDACTED>\n"
    )
    findings = scan_secrets.scan_tree(tmp_path)
    critical = [x for x in findings if x.severity == "critical"]
    assert critical == []


def test_committed_env_files_flagged(tmp_path: Path):
    (tmp_path / ".env").write_text("SECRET_KEY=change-me\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "credentials.env").write_text("AZURE_SEARCH_KEY=\n")
    findings = scan_secrets.scan_tree(tmp_path)
    committed = [x for x in findings if x.category == "committed_env"]
    assert len(committed) == 2
    assert all(x.severity == "critical" for x in committed)
    # .env.example itself must NOT be flagged as a committed env file.
    (tmp_path / ".env.example").write_text("SECRET_KEY=change-me\n")
    findings = scan_secrets.scan_tree(tmp_path)
    assert not any(x.path.endswith(".env.example") and x.category == "committed_env"
                   for x in findings)


def test_notebook_source_and_outputs_scanned(tmp_path: Path):
    nb = {
        "cells": [
            {"cell_type": "code", "metadata": {},
             "source": [f"url = \"https://x.blob.core.windows.net/c/f?{FAKE_SAS}\"\n"],
             "outputs": []},
            {"cell_type": "code", "metadata": {},
             "source": ["print('clean')\n"],
             "outputs": [{"output_type": "execute_result",
                          "data": {"text/plain": [f"key={FAKE_OPENAI_KEY}\n"]}}]},
        ],
        "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
    }
    (tmp_path / "nb.ipynb").write_text(json.dumps(nb))
    findings = scan_secrets.scan_tree(tmp_path)
    cats = {x.category for x in findings}
    assert "azure_sas" in cats
    assert "azure_openai_key" in cats
    assert FAKE_SAS not in json.dumps([x.as_dict() for x in findings])


def test_notebook_image_blobs_not_flagged(tmp_path: Path):
    # A 1200-char base64 blob (chart image) must not be treated as a key.
    blob = "iVBORw0KGgoAAAANSUhEUgAA" + "A" * 1200 + "=="
    nb = {"cells": [{"cell_type": "code", "metadata": {}, "source": ["x = 1\n"],
                     "outputs": [{"output_type": "display_data",
                                  "data": {"image/png": blob}}]}],
          "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
    (tmp_path / "chart.ipynb").write_text(json.dumps(nb))
    assert scan_secrets.scan_tree(tmp_path) == []


def test_notebook_redacted_placeholder_not_flagged(tmp_path: Path):
    nb = {"cells": [{"cell_type": "code", "metadata": {},
                     "source": ["url = \"https://x.blob.core.windows.net/c/f?sv=2020-08-04&sig=<SAS_TOKEN_REDACTED>\"\n"],
                     "outputs": []}],
          "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
    (tmp_path / "redacted.ipynb").write_text(json.dumps(nb))
    assert scan_secrets.scan_tree(tmp_path) == []


def test_skipped_dirs_ignored(tmp_path: Path):
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "secret.txt").write_text(f"{FAKE_SAS}\n")
    (tmp_path / "clean.txt").write_text("hello\n")
    assert scan_secrets.scan_tree(tmp_path) == []


def test_db_url_local_dev_is_warning_remote_is_critical(tmp_path: Path):
    f = tmp_path / "db.txt"
    # Localhost URL with a non-trivial password: warning, not critical.
    f.write_text("DATABASE_URL=postgresql://rag:localdevpass9@localhost:5432/ragstudio\n")
    findings = scan_secrets.scan_tree(tmp_path)
    assert any(x.category == "db_password_local_dev" and x.severity == "warning"
               for x in findings)
    assert not any(x.severity == "critical" for x in findings)
    # The repo's own .env.example uses rag:rag (3 chars, below the scanner's
    # 4-char threshold) on localhost: reviewed manually, local-dev only.
    f.write_text("DATABASE_URL=postgresql+psycopg://rag:rag@localhost:5432/ragstudio\n")
    assert scan_secrets.scan_tree(tmp_path) == []
    # Textbook placeholders are warnings, never critical.
    f.write_text("DATABASE_URL=postgresql://user:pass@host:5432/db\n")
    findings = scan_secrets.scan_tree(tmp_path)
    assert any(x.category == "db_password_local_dev" and x.severity == "warning"
               for x in findings)
    assert not any(x.severity == "critical" for x in findings)
    f.write_text('secret = "api-key: sk-abcdefgh12345678 and password=hunter2 secret"\n')
    findings = scan_secrets.scan_tree(tmp_path)
    assert not any(x.severity == "critical" for x in findings)

    f.write_text("DATABASE_URL=postgresql://app:FAKEstr0ngDbPass99@db.example.com:5432/app\n")
    findings = scan_secrets.scan_tree(tmp_path)
    assert any(x.category == "db_password" and x.severity == "critical" for x in findings)


def test_hashed_password_code_not_flagged_but_real_conn_password_is(tmp_path: Path):
    f = tmp_path / "auth.py"
    f.write_text(
        "user = models.User(email=p.email, hashed_password=get_password_hash(p.password))\n"
        "x = check(password=payload.password)\n"
    )
    assert scan_secrets.scan_tree(tmp_path) == []
    f.write_text("conn = 'Server=db.example.com;Password=FAKEr3alPassw0rd99;'\n")
    findings = scan_secrets.scan_tree(tmp_path)
    assert any(x.category == "db_password" and x.severity == "critical" for x in findings)


def test_secret_key_dev_default_by_reference_is_warning(tmp_path: Path):
    f = tmp_path / "config.py"
    f.write_text('DEV_SECRET = "dev-only-insecure-secret-change-me"\nSECRET_KEY: str = DEV_SECRET\n')
    findings = scan_secrets.scan_tree(tmp_path)
    assert any(x.category == "jwt_secret" and x.severity == "warning" for x in findings)
    assert not any(x.severity == "critical" for x in findings)


def test_exclude_option(tmp_path: Path):
    dirty = tmp_path / "dirty.py"
    dirty.write_text(f"token {FAKE_SAS}\n")
    proc = run_scanner("--path", str(tmp_path), "--exclude", "dirty.py", cwd=tmp_path)
    assert proc.returncode == 0
    assert FAKE_SAS not in proc.stdout


def test_cli_exit_codes_and_no_secret_in_output(tmp_path: Path):
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "a.txt").write_text("nothing here\n")
    proc = run_scanner("--path", str(clean), cwd=tmp_path)
    assert proc.returncode == 0
    assert "no findings" in proc.stdout.lower()

    dirty = tmp_path / "dirty"
    dirty.mkdir()
    (dirty / "a.txt").write_text(f"token {FAKE_SAS}\n")
    proc = run_scanner("--path", str(dirty), cwd=tmp_path)
    assert proc.returncode == 1
    assert FAKE_SAS not in proc.stdout
    assert "FAKEs3cr3t" not in proc.stdout
    assert "azure_sas" in proc.stdout

    proc = run_scanner("--path", str(dirty), "--format", "json", cwd=tmp_path)
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["summary"]["critical"] == 1
    assert FAKE_SAS not in proc.stdout

    # --fail-on all: a warning-only tree must fail.
    warn = tmp_path / "warn"
    warn.mkdir()
    (warn / "c.py").write_text(f'SECRET_KEY = "{scan_secrets.DEV_SECRET_VALUE}"\n')
    assert run_scanner("--path", str(warn), cwd=tmp_path).returncode == 0
    assert run_scanner("--path", str(warn), "--fail-on", "all", cwd=tmp_path).returncode == 1

    # Usage error: missing directory -> exit 2.
    assert run_scanner("--path", str(tmp_path / "nope"), cwd=tmp_path).returncode == 2
    assert run_scanner("--bad-flag", cwd=tmp_path).returncode == 2
