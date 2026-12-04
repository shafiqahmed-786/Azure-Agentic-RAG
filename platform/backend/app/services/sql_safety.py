"""Read-only SQL validation for the SQL agent. Pure + tested. No eval/exec."""
from __future__ import annotations

import re

FORBIDDEN = {"insert", "update", "delete", "drop", "alter", "create", "truncate", "grant",
             "revoke", "merge", "call", "exec", "execute", "attach", "detach", "vacuum", "pragma"}


def validate_readonly_sql(sql: str, allowed_tables: set[str] | None = None) -> str:
    """Allow only a single SELECT / WITH...SELECT. Raises ValueError otherwise."""
    if not sql or not sql.strip():
        raise ValueError("Empty SQL")
    s = sql.strip()
    if s.endswith(";"):
        s = s[:-1].strip()
    if ";" in s:
        raise ValueError("Multiple statements are not allowed")
    if "--" in s or "/*" in s or "*/" in s:
        raise ValueError("SQL comments are not allowed")
    first = s.split(None, 1)[0].lower()
    if first not in ("select", "with"):
        raise ValueError("Only SELECT queries are allowed")
    if first == "with":
        if not re.search(r"\bselect\b", s.lower()):
            raise ValueError("WITH query must contain a SELECT")
    words = set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", s.lower()))
    bad = words & FORBIDDEN
    if bad:
        raise ValueError(f"Forbidden keyword(s): {sorted(bad)}")
    if allowed_tables is not None:
        # CTE names defined in WITH ... AS are not real tables.
        ctes = set(re.findall(r"(?:with|,)\s*([a-zA-Z_][a-zA-Z0-9_]*)\s+as\s*\(", s.lower()))
        tables = set(re.findall(r"(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_]*)", s.lower()))
        unknown = tables - {t.lower() for t in allowed_tables} - ctes
        if unknown:
            raise ValueError(f"Unknown table(s): {sorted(unknown)}")
    return s
