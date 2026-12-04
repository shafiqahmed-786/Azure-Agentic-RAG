#!/usr/bin/env python3
"""Secret scanner for Agentic RAG Studio (Enterprise Edition).

Reusable, CI-runnable. Scans a directory tree for committed secrets with a
focus on Azure credentials:

  - Azure SAS signatures (``sig=`` / signed-URL params)
  - Azure Storage account keys (``AccountKey=`` + base64 value)
  - Azure OpenAI / OpenAI API keys, Azure AI Search admin keys
  - Cosmos DB keys / connection strings, DB passwords in connection strings
  - Private API tokens (``api-key`` headers, ``Bearer`` tokens, named keys)
  - JWT signing secrets (non-placeholder ``SECRET_KEY`` values)
  - Private keys (``-----BEGIN ... PRIVATE KEY-----``)
  - Connection strings with embedded secrets
  - Committed ``.env`` files (any ``.env`` except ``.env.example``) and
    ``credentials.env`` anywhere in the tree

Notebook-aware: ``*.ipynb`` files are parsed as JSON and scanned in cell
source, outputs, metadata and attachments — except base64 image blobs
(``image/png`` / ``image/jpeg`` output data and ``attachments``), which are
skipped so embedded charts do not produce false positives. A notebook that
fails to parse is reported as a warning (``notebook_invalid``).

Safety: secret values are NEVER printed. Output contains only the file path,
category, line number and a redacted context line (the matched secret span
is replaced with ``[REDACTED]`` before anything is emitted, and the line is
truncated). The same masking applies to ``--format json``.

Exit codes: 0 = clean at the requested ``--fail-on`` level,
1 = findings at/above that level, 2 = usage error.

``--exclude`` takes a glob matched against the path relative to ``--path``
and is for documented synthetic fixtures only — currently the scanner's own
test file (``scripts/security/test_scan_secrets.py``), whose FAKE* values
exist to prove detection. CI excludes exactly that file; everything else
in the tree is scanned. Do not use ``--exclude`` to silence real findings.

Usage:
    python scripts/security/scan_secrets.py [--path DIR]
        [--format text|json] [--fail-on critical|all]
        [--exclude GLOB ...]
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

# ---------------------------------------------------------------------------
# Allowlist
# ---------------------------------------------------------------------------

SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", ".next",
    "dist", "build", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "target", ".tox", ".eggs",
}

# Binary / non-text extensions never scanned (content sniffing also applies).
SKIP_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp",
    ".pptx", ".vsdx", ".zip", ".gz", ".tar", ".pdf", ".woff", ".woff2",
    ".ttf", ".eot", ".pyc", ".pyo", ".db", ".sqlite", ".sqlite3",
    ".mp3", ".mp4", ".wav", ".parquet",
}

# Values that are placeholders / templates / examples, never real secrets.
PLACEHOLDER_MARKERS = (
    "<redacted>", "<sas_token_redacted>", "redacted",
    "change-me", "your-key-here", "your-api-key", "your_secret_here",
    "example.com", "example", "placeholder", "xxx",
    "${", "todo", "insert-", "replace-me", "dummy",
)
# The one known dev-only default in this repo (platform/backend/app/config.py).
# It is documented as dev-only and production startup raises if it is still
# set when ENV=production. It is reported as a *warning*, not critical.
DEV_SECRET_VALUE = "dev-only-insecure-secret-change-me"

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres", "redis", "db"}
# Textbook / joke / placeholder passwords: never real credentials. "pass" is
# the canonical `user:pass@host` docs example; "hunter2" is the canonical
# joke password used in redaction tests and examples.
TRIVIAL_PASSWORDS = {
    "rag", "password", "pass", "pwd", "postgres", "admin", "dev", "test",
    "changeme", "hunter2",
}


def is_placeholder(value: str) -> bool:
    """True when a candidate secret value is obviously not a real secret."""
    v = value.strip().strip("\"'").lower()
    if not v:
        return True
    if any(marker in v for marker in PLACEHOLDER_MARKERS):
        return True
    if v.startswith("<") and v.endswith(">"):
        return True
    if v in {"none", "null", "empty"}:
        return True
    # Template / env references, e.g. ${POSTGRES_PASSWORD:-rag}, os.environ[...].
    if v.startswith(("$", "os.environ", "getenv", "environ")):
        return True
    if "os.environ" in v or "getenv(" in v:
        return True
    return False


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------

@dataclass
class Finding:
    path: str
    category: str
    severity: str  # "critical" | "warning"
    line: int
    context: str  # redacted: matched secret span replaced, truncated
    detail: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def redact_line(line: str, spans: list[tuple[int, int]]) -> str:
    """Replace every secret span with [REDACTED] and truncate.

    Spans are (start, end) offsets into *line*. Replacement happens before
    truncation, so no secret value can leak through a long line.
    """
    if not spans:
        masked = line.strip()
    else:
        out: list[str] = []
        pos = 0
        for start, end in sorted(spans):
            start = max(0, min(start, len(line)))
            end = max(start, min(end, len(line)))
            out.append(line[pos:start])
            out.append("[REDACTED]")
            pos = end
        out.append(line[pos:])
        masked = "".join(out).strip()
    # Keep context short: at most 120 chars, cut mid-token safely (already redacted).
    return masked[:120]


# ---------------------------------------------------------------------------
# Pattern checks (each returns findings for one line)
# ---------------------------------------------------------------------------

SAS_RE = re.compile(r"sig=([A-Za-z0-9%+/=_-]{20,})")
# Signed-URL params without sig= are not enough on their own; flag the pair.
SAS_PARAMS_RE = re.compile(r"[?&](?:sv|se|sp|sr|st)=[^&\s\"']+", re.IGNORECASE)
STORAGE_KEY_RE = re.compile(r"AccountKey=([A-Za-z0-9+/=]{40,})")
PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
NAMED_KEY_RE = re.compile(
    r"(AZURE_OPENAI_API_KEY|OPENAI_API_KEY|AZURE_SEARCH_KEY|AZURE_COSMOSDB_KEY"
    r"|TAVILY_API_KEY|SERPAPI_KEY|GITHUB_TOKEN|BOT_SERVICE_DIRECT_LINE_SECRET)"
    r"\s*[:=]\s*[\"']?([A-Za-z0-9_\-+/=]{16,})[\"']?"
)
API_KEY_HEADER_RE = re.compile(
    r"[\"']api-key[\"']\s*:\s*[\"']([0-9a-fA-F]{32}|[A-Za-z0-9+/=]{32,})[\"']"
)
BEARER_RE = re.compile(r"Bearer\s+([A-Za-z0-9._~+/-]{20,}={0,2})")
SECRET_KEY_RE = re.compile(
    r"(SECRET_KEY|JWT_SECRET)\s*[:=]\s*[\"']([^\"'\s]{8,})[\"']?"
)
CONN_PWD_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:Password|pwd)\s*=\s*([^;\"'\s]{4,})", re.IGNORECASE
)
DB_URL_RE = re.compile(
    r"(?:postgresql|postgres|mysql|mariadb|sqlserver|mongodb(?:\+srv)?)"
    r"(?:\+[a-z0-9]+)?://"
    r"([^:/\s]+):([^@/\s]{4,})@([^:/\s]+)"
)
CONN_MARKER_RE = re.compile(
    r"(Server=|Data Source=|AccountName=|DefaultEndpointsProtocol=|AccountEndpoint=)",
    re.IGNORECASE,
)
# 32-char hex (Azure AI Search admin key shape) only counts in a key context.
HEX32_RE = re.compile(r"\b[0-9a-fA-F]{32}\b")
BASE64_LONG_LINE_RE = re.compile(r"^[A-Za-z0-9+/=\s]{500,}$")


def _value_finding(path: str, line_no: int, line: str, category: str,
                   severity: str, value: str, value_start: int,
                   detail: str = "") -> Finding:
    span = (value_start, value_start + len(value))
    return Finding(
        path=path, category=category, severity=severity, line=line_no,
        context=redact_line(line, [span]), detail=detail,
    )


def check_line(path: str, line_no: int, line: str) -> list[Finding]:
    """Run every value-pattern check against one (already de-blobbed) line."""
    findings: list[Finding] = []
    covered_spans: list[tuple[int, int]] = []  # spans already explained

    def already_covered(start: int, end: int) -> bool:
        return any(start < e and end > s for s, e in covered_spans)

    # --- private key ---------------------------------------------------
    m = PRIVATE_KEY_RE.search(line)
    if m:
        findings.append(Finding(
            path=path, category="private_key", severity="critical",
            line=line_no,
            context=redact_line(line, [(m.start(), m.end())]),
            detail="PEM private key block",
        ))
        covered_spans.append((m.start(), m.end()))

    # --- Azure SAS ------------------------------------------------------
    for m in SAS_RE.finditer(line):
        value = m.group(1)
        if is_placeholder(value):
            continue
        findings.append(_value_finding(
            path, line_no, line, "azure_sas", "critical", value,
            m.start(1), "SAS signature (sig=) in URL or connection string",
        ))
        covered_spans.append((m.start(1), m.end(1)))

    # --- Azure Storage / Cosmos account key -----------------------------
    for m in STORAGE_KEY_RE.finditer(line):
        value = m.group(1)
        # listKeys()/parameters()/template expressions are not secrets.
        if (value.startswith(("listKeys", "parameters", "${", "[", "reference"))
                or is_placeholder(value)):
            continue
        category = ("cosmos_key" if "AccountEndpoint=" in line
                    else "azure_storage_key")
        findings.append(_value_finding(
            path, line_no, line, category, "critical", value,
            m.start(1), "Storage/Cosmos account key (AccountKey=)",
        ))
        covered_spans.append((m.start(1), m.end(1)))

    # --- named API keys --------------------------------------------------
    for m in NAMED_KEY_RE.finditer(line):
        name, value = m.group(1), m.group(2)
        if is_placeholder(value):
            continue
        if name == "AZURE_SEARCH_KEY" and not re.fullmatch(r"[0-9a-fA-F]{32}", value):
            # Search keys are 32 hex chars; anything else in that variable is
            # still a key-shaped value, so flag it under the same category.
            pass
        category = {
            "AZURE_OPENAI_API_KEY": "azure_openai_key",
            "OPENAI_API_KEY": "azure_openai_key",
            "AZURE_SEARCH_KEY": "azure_search_key",
            "AZURE_COSMOSDB_KEY": "cosmos_key",
        }.get(name, "api_token")
        findings.append(_value_finding(
            path, line_no, line, category, "critical", value,
            m.start(2), f"Named key {name}",
        ))
        covered_spans.append((m.start(2), m.end(2)))

    # --- api-key header (32-hex admin key shape) -------------------------
    for m in API_KEY_HEADER_RE.finditer(line):
        value = m.group(1)
        if is_placeholder(value) or already_covered(m.start(1), m.end(1)):
            continue
        findings.append(_value_finding(
            path, line_no, line, "azure_search_key", "critical", value,
            m.start(1), "api-key header with admin-key-shaped value",
        ))
        covered_spans.append((m.start(1), m.end(1)))

    # --- Bearer token ----------------------------------------------------
    for m in BEARER_RE.finditer(line):
        value = m.group(1)
        if is_placeholder(value) or already_covered(m.start(1), m.end(1)):
            continue
        # Skip obvious non-tokens (template / env refs).
        if value.startswith(("$", "{")):
            continue
        findings.append(_value_finding(
            path, line_no, line, "api_token", "critical", value,
            m.start(1), "Bearer token",
        ))
        covered_spans.append((m.start(1), m.end(1)))

    # --- JWT signing secret ----------------------------------------------
    for m in SECRET_KEY_RE.finditer(line):
        value = m.group(2)
        # Check the known dev-only default FIRST: its literal value contains
        # "change-me", which would otherwise be swallowed by is_placeholder.
        if value == DEV_SECRET_VALUE:
            findings.append(_value_finding(
                path, line_no, line, "jwt_secret", "warning", value,
                m.start(2),
                "Known dev-only default SECRET_KEY (production startup "
                "raises if still set); rotate/set a real secret per env",
            ))
            covered_spans.append((m.start(2), m.end(2)))
            continue
        if is_placeholder(value):
            continue
        findings.append(_value_finding(
            path, line_no, line, "jwt_secret", "critical", value,
            m.start(2), "Non-placeholder JWT signing secret",
        ))
        covered_spans.append((m.start(2), m.end(2)))

    # --- DB password in connection string --------------------------------
    for m in CONN_PWD_RE.finditer(line):
        value = m.group(1)
        if is_placeholder(value) or already_covered(m.start(1), m.end(1)):
            continue
        if value.startswith(("$", "{")):
            continue
        # Code, not a connection string: hashed_password=get_password_hash(...),
        # password=payload.password (attribute access, trailing call punctuation
        # tolerated). A real password with dots/digits/symbols is still flagged.
        if "(" in value or re.fullmatch(r"[A-Za-z_]\w*\.[A-Za-z_]\w*[),;]*", value):
            continue
        if value.lower() in TRIVIAL_PASSWORDS:
            severity, category = "warning", "db_password_local_dev"
            detail = ("Trivial/illustrative password (textbook placeholder, "
                      "not a real credential)")
        else:
            severity, category = "critical", "db_password"
            detail = "Password embedded in connection string"
        findings.append(_value_finding(
            path, line_no, line, category, severity, value,
            m.start(1), detail,
        ))
        covered_spans.append((m.start(1), m.end(1)))

    # --- SECRET_KEY assigned the known dev-only default by reference ------
    # Assignment only (a single `=`; `== DEV_SECRET` comparisons in the
    # production guard do not count). No literal secret is on the line, but
    # the dev default stays visible to the scanner.
    if re.search(r"SECRET_KEY\s*(?::[^=\n]*)?=(?!=)\s*DEV_SECRET\b", line):
        findings.append(Finding(
            path=path, category="jwt_secret", severity="warning",
            line=line_no, context=line.strip()[:120],
            detail="SECRET_KEY defaults to the known dev-only DEV_SECRET; "
                   "production startup raises if still set",
        ))

    # --- DB URL with user:password@host -----------------------------------
    for m in DB_URL_RE.finditer(line):
        user, password, host = m.group(1), m.group(2), m.group(3)
        if is_placeholder(password) or password.startswith(("$", "{")):
            continue
        if already_covered(m.start(2), m.end(2)):
            continue
        if host.lower() in LOCAL_HOSTS or password.lower() in TRIVIAL_PASSWORDS:
            severity, category = "warning", "db_password_local_dev"
            if password.lower() in TRIVIAL_PASSWORDS:
                detail = ("Trivial/illustrative password (textbook placeholder, "
                          "not a real credential)")
            else:
                detail = ("Local-dev database URL (localhost/docker host); "
                          "not usable outside local dev")
        else:
            severity, category = "critical", "db_password"
            detail = "Password embedded in database URL"
        findings.append(_value_finding(
            path, line_no, line, category, severity, password,
            m.start(2), detail,
        ))
        covered_spans.append((m.start(2), m.end(2)))

    # --- generic connection string with an embedded secret ---------------
    # Only fires when a connection-string marker is present and some secret
    # span on the line was NOT already explained by a specific rule.
    if CONN_MARKER_RE.search(line) and findings:
        pass  # specific rules already explain this line; no generic finding.
    elif CONN_MARKER_RE.search(line):
        # Marker present but no specific secret matched; check for a
        # suspicious long token after '=' as a last resort.
        for m in re.finditer(r"=\s*([A-Za-z0-9+/=]{32,})", line):
            value = m.group(1)
            if is_placeholder(value) or already_covered(m.start(1), m.end(1)):
                continue
            findings.append(_value_finding(
                path, line_no, line, "connection_string", "critical", value,
                m.start(1), "Long token inside a connection string",
            ))
            break

    return findings


# ---------------------------------------------------------------------------
# File / tree scanning
# ---------------------------------------------------------------------------

def is_text_file(path: Path) -> bool:
    if path.suffix.lower() in SKIP_EXTENSIONS:
        return False
    try:
        with path.open("rb") as fh:
            chunk = fh.read(8192)
    except OSError:
        return False
    return b"\x00" not in chunk


def scan_text_lines(path: Path, rel: str) -> list[Finding]:
    try:
        text = path.read_text(encoding="utf-8", errors="strict")
    except (UnicodeDecodeError, OSError):
        return []
    findings: list[Finding] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        # Skip pure base64 blob lines (notebook image/png outputs, etc.).
        if len(line) > 500 and BASE64_LONG_LINE_RE.match(line.strip()):
            continue
        findings.extend(check_line(rel, line_no, line))
    return findings


def _walk_notebook_strings(node, path_parts: list[str]):
    """Yield (json-path, string) for every string in a parsed notebook,
    skipping base64 image blobs (attachments and image/* output data)."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "attachments":
                continue
            if key in {"image/png", "image/jpeg", "image/gif", "application/pdf"}:
                continue
            yield from _walk_notebook_strings(value, path_parts + [str(key)])
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _walk_notebook_strings(value, path_parts + [f"[{i}]"])
    elif isinstance(node, str):
        yield (".".join(path_parts), node)


def scan_notebook(path: Path, rel: str) -> list[Finding]:
    """Scan a *.ipynb as JSON (source/outputs/metadata), not as raw text,
    so base64 image data is never mistaken for a secret."""
    try:
        raw = path.read_text(encoding="utf-8")
        nb = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError, OSError):
        return [Finding(path=rel, category="notebook_invalid", severity="warning",
                        line=1, context="[notebook could not be parsed as JSON]",
                        detail="Notebook is not valid JSON; scan its raw text manually")]
    raw_lines = raw.splitlines()
    findings: list[Finding] = []

    def find_line(needle: str) -> int:
        # Best-effort line number: first raw line containing a distinctive
        # fragment of the string that held the match.
        frag = needle.strip().splitlines()[0][:40] if needle.strip() else ""
        if len(frag) < 8:
            return 1
        for i, raw_line in enumerate(raw_lines, start=1):
            if frag in raw_line:
                return i
        return 1

    seen: set[tuple[str, str, int]] = set()
    for _json_path, text in _walk_notebook_strings(nb, []):
        if len(text) > 2000 and re.fullmatch(r"[A-Za-z0-9+/=\s]+", text.strip() or ""):
            continue  # base64 blob (image data)
        for sub_no, sub_line in enumerate(text.splitlines(), start=1):
            if len(sub_line) > 500 and BASE64_LONG_LINE_RE.match(sub_line.strip()):
                continue
            for finding in check_line(rel, find_line(sub_line), sub_line):
                key = (finding.category, finding.context, finding.line)
                if key in seen:
                    continue
                seen.add(key)
                findings.append(finding)
    return findings


def scan_file(path: Path, root: Path) -> list[Finding]:
    rel = str(path.relative_to(root))
    # Committed .env / credentials.env: the filename itself is the finding.
    name = path.name
    if name == "credentials.env":
        return [Finding(path=rel, category="committed_env", severity="critical",
                        line=1, context="credentials.env",
                        detail="Committed credentials file (excluded from this repo)")]
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return [Finding(path=rel, category="committed_env", severity="critical",
                        line=1, context=name,
                        detail="Committed .env file; only .env.example may be committed")]
    if name == ".env.example":
        # Placeholders only by convention, but still value-scan it: a real
        # secret accidentally left in the example must be caught.
        return scan_text_lines(path, rel)
    if not is_text_file(path):
        return []
    if path.suffix.lower() == ".ipynb":
        return scan_notebook(path, rel)
    return scan_text_lines(path, rel)


def scan_tree(root: Path, excludes: list[str] | None = None) -> list[Finding]:
    findings: list[Finding] = []
    excludes = excludes or []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = str(path.relative_to(root))
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if any(fnmatch.fnmatch(rel, pattern) for pattern in excludes):
            continue
        findings.extend(scan_file(path, root))
    # Deterministic order: path, then line, then category.
    findings.sort(key=lambda f: (f.path, f.line, f.category))
    return findings


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan a directory tree for committed secrets (Azure-focused).")
    parser.add_argument("--path", default=".",
                        help="Root directory to scan (default: current directory)")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--fail-on", choices=["critical", "all"], default="critical",
                        help="Severity that fails the scan (default: critical)")
    parser.add_argument("--exclude", action="append", default=[],
                        help="Glob (relative to --path) to exclude; repeatable. "
                             "Only for documented synthetic fixtures.")
    args = parser.parse_args(argv)

    root = Path(args.path)
    if not root.is_dir():
        print(f"error: --path {args.path!r} is not a directory", file=sys.stderr)
        return 2

    findings = scan_tree(root, excludes=args.exclude)
    critical = [f for f in findings if f.severity == "critical"]
    warnings = [f for f in findings if f.severity == "warning"]

    if args.format == "json":
        print(json.dumps({
            "path": str(root),
            "summary": {
                "total": len(findings),
                "critical": len(critical),
                "warning": len(warnings),
            },
            "findings": [f.as_dict() for f in findings],
        }, indent=2))
    else:
        if not findings:
            print(f"OK: no findings in {root} "
                  f"({len(critical)} critical, {len(warnings)} warning)")
        else:
            for f in findings:
                print(f"{f.severity.upper():8} {f.path}:{f.line} "
                      f"[{f.category}] {f.context}")
                if f.detail:
                    print(f"         {f.detail}")
            print(f"\nSummary: {len(findings)} finding(s) in {root} — "
                  f"{len(critical)} critical, {len(warnings)} warning")

    failing = findings if args.fail_on == "all" else critical
    return 1 if failing else 0


if __name__ == "__main__":
    raise SystemExit(main())
