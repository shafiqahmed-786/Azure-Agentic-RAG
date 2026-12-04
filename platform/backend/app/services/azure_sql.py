"""Azure SQL data source for the SQL agent.

- Read-only: every query passes through the existing
  ``app.services.sql_safety.validate_readonly_sql`` (single SELECT/WITH,
  no comments, forbidden keywords rejected, optional table allowlist).
- Connection via SQLAlchemy URL from AZURE_SQL_CONNECTION_STRING (pyodbc /
  ODBC driver is only needed when the URL uses it; no pyodbc import here).
  An engine can be injected for tests (``AzureSQLDataSource(engine=...)``).
- Timeout + row limit enforced; every executed query is appended to an
  in-memory audit log (query text, row count, duration, timestamp) and
  logged — never the connection string.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from sqlalchemy import text as sa_text

from app.config import get_settings
from app.services.providers import ProviderNotConfigured
from app.services.sql_safety import validate_readonly_sql

logger = logging.getLogger(__name__)

# Audit log: in-memory, process-local (persist to a table in production).
AUDIT_LOG: list[dict] = []


class AzureSQLDataSource:
    def __init__(self, connection_string: str | None = None,
                 allowed_tables: set[str] | None = None,
                 max_rows: int = 100, engine=None):
        s = get_settings()
        self.connection_string = connection_string or s.AZURE_SQL_CONNECTION_STRING
        if not self.connection_string and engine is None:
            raise ProviderNotConfigured(
                "Azure SQL not configured: set AZURE_SQL_CONNECTION_STRING")
        self.allowed_tables = allowed_tables
        self.max_rows = max_rows
        self.timeout_s = s.AZURE_SQL_TIMEOUT_S
        self._engine = engine

    def _get_engine(self):
        if self._engine is not None:
            return self._engine
        from sqlalchemy import create_engine
        self._engine = create_engine(self.connection_string,
                                     connect_args={"timeout": self.timeout_s})
        return self._engine

    def query(self, sql: str, params: dict | None = None) -> dict:
        """Validate (read-only) then run. Returns {columns, rows, row_count,
        truncated, duration_ms}. Raises ValueError for unsafe SQL."""
        clean = validate_readonly_sql(sql, allowed_tables=self.allowed_tables)
        t0 = time.time()
        engine = self._get_engine()
        with engine.connect() as conn:
            result = conn.execute(sa_text(clean), params or {})
            columns = list(result.keys())
            rows = [dict(r) for r in result.mappings().fetchmany(self.max_rows + 1)]
        truncated = len(rows) > self.max_rows
        rows = rows[: self.max_rows]
        duration_ms = int((time.time() - t0) * 1000)
        entry = {"sql": clean, "row_count": len(rows), "truncated": truncated,
                 "duration_ms": duration_ms,
                 "at": datetime.now(timezone.utc).isoformat()}
        AUDIT_LOG.append(entry)
        logger.info("azure_sql query row_count=%s truncated=%s duration_ms=%s",
                    len(rows), truncated, duration_ms)
        return {"columns": columns, "rows": rows, "row_count": len(rows),
                "truncated": truncated, "duration_ms": duration_ms}

    def health_check(self) -> dict:
        t0 = time.time()
        try:
            engine = self._get_engine()
            with engine.connect() as conn:
                conn.execute(sa_text("SELECT 1"))
            return {"configured": True, "reachable": True,
                    "latency_ms": int((time.time() - t0) * 1000), "error": None}
        except Exception as e:
            return {"configured": True, "reachable": False,
                    "latency_ms": int((time.time() - t0) * 1000),
                    "error": f"{type(e).__name__}: {str(e)[:200]}"}


def azure_sql_health() -> dict:
    s = get_settings()
    if not s.AZURE_SQL_CONNECTION_STRING:
        return {"configured": False, "reachable": None, "latency_ms": None, "error": None}
    try:
        return AzureSQLDataSource().health_check()
    except ProviderNotConfigured as e:
        return {"configured": True, "reachable": False, "latency_ms": None, "error": str(e)}
