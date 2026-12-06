"""
trustgrid/local/duckdb_adapter.py
DuckDB-backed SQL adapter for local development.

Replaces Databricks SQL Warehouse calls when TG_LOCAL_MODE=true.
DuckDB speaks a SQL dialect very close to Spark SQL, making it an ideal
stand-in: window functions, UNNEST, STRUCT, JSON functions all work.

Spark SQL differences handled here:
  - DESCRIBE HISTORY → synthetic version table
  - current_catalog() / current_database() → DuckDB equivalents
  - BOOLEAN literals (Spark: TRUE/FALSE, DuckDB: same — no change needed)
  - TIMESTAMP columns: stored as VARCHAR in seed data, cast on read
"""
from __future__ import annotations

import logging
import os
import re
import threading
from datetime import datetime
from pathlib import Path

import pandas as pd

_log = logging.getLogger("trustgrid.local.duckdb")
_lock = threading.Lock()
_duck_conn = None   # module-level singleton


def _duck_path() -> str:
    return os.environ.get("TG_DUCK_PATH", "/data/trustgrid.db")


def get_conn():
    """Return (or create) the singleton DuckDB connection."""
    global _duck_conn
    with _lock:
        if _duck_conn is None:
            try:
                import duckdb
            except ImportError as e:
                raise RuntimeError(
                    "duckdb is required for local mode. Run: pip install duckdb"
                ) from e
            path = _duck_path()
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            _duck_conn = duckdb.connect(path, read_only=False)
            _log.info("[local] DuckDB connected at %s", path)
    return _duck_conn


def _rewrite_sql(sql: str) -> str | None:
    """
    Translate Spark SQL constructs to DuckDB equivalents.
    Returns None if the query should be silently skipped (e.g. SET commands).
    """
    s = sql.strip()

    # Skip Spark session config statements
    if re.match(r"^\s*SET\s+", s, re.IGNORECASE):
        return None

    # DESCRIBE HISTORY <table> — return a synthetic 1-row result
    m = re.match(r"DESCRIBE\s+HISTORY\s+(\S+)", s, re.IGNORECASE)
    if m:
        table = m.group(1).strip().strip("`").replace(".", "_")
        return (
            "SELECT 1 AS version, current_timestamp AS timestamp, "
            "'WRITE' AS operation, 'local_user' AS userName"
        )

    # DESCRIBE TABLE / DESCRIBE <table>
    m = re.match(r"DESCRIBE\s+(?:TABLE\s+)?(\S+)", s, re.IGNORECASE)
    if m:
        fqn = m.group(1).strip().strip("`")
        local_table = _fqn_to_local(fqn)
        return (
            f"SELECT column_name AS col_name, data_type AS data_type "
            f"FROM information_schema.columns "
            f"WHERE table_name = '{local_table}' "
            f"ORDER BY ordinal_position"
        )

    # Spark backtick identifiers → DuckDB double-quoted identifiers
    # Must run BEFORE three-part name rewriting so `cat.schema.table` doesn't break
    s = re.sub(r'`([^`]+)`', lambda m: '"' + m.group(1) + '"', s)

    # Spark REGEXP_LIKE(col, pat) → DuckDB regexp_matches(col, pat)
    s = re.sub(r'\bREGEXP_LIKE\b', 'regexp_matches', s, flags=re.IGNORECASE)

    # current_catalog() / current_database()
    s = re.sub(r"current_catalog\(\)", "'trustgrid'", s, flags=re.IGNORECASE)
    s = re.sub(r"current_database\(\)", "'qa_engine'", s, flags=re.IGNORECASE)

    # Three-part names → local table names: cat.schema.table → cat__schema__table
    s = _rewrite_three_part_names(s)

    # BOOLEAN literals are same in DuckDB — no change

    # current_timestamp without () — DuckDB needs current_timestamp (no parens ok)
    # Spark: current_timestamp() → DuckDB: current_timestamp (both work)

    return s


def _fqn_to_local(fqn: str) -> str:
    """Convert catalog.schema.table → catalog__schema__table for DuckDB."""
    return fqn.replace(".", "__").strip("`")


def _rewrite_three_part_names(sql: str) -> str:
    """Replace three-part table names (a.b.c) with local flattened names."""
    # Match word.word.word that is NOT inside a string literal
    # Simple approach: replace patterns like `cat.schema.table` with cat__schema__table
    def replacer(m: re.Match) -> str:
        full = m.group(0)
        parts = full.split(".")
        if len(parts) == 3:
            return "__".join(parts)
        return full

    # Match identifiers with exactly two dots (three parts), avoid URLs
    pattern = r'\b([a-zA-Z_][a-zA-Z0-9_]*)\.([a-zA-Z_][a-zA-Z0-9_]*)\.([a-zA-Z_][a-zA-Z0-9_]*)\b'
    return re.sub(pattern, replacer, sql)


def qry_local(sql: str, context: str = "") -> pd.DataFrame:
    """Execute a SELECT query against DuckDB and return a DataFrame."""
    rewritten = _rewrite_sql(sql)
    if rewritten is None:
        return pd.DataFrame()
    conn = get_conn()
    try:
        with _lock:
            result = conn.execute(rewritten).fetchdf()
        return result
    except Exception as exc:
        _log.warning("[local] qry failed context=%s sql=%s error=%s", context, rewritten[:200], exc)
        return pd.DataFrame()


def qry_exec_local(sql: str, context: str = "") -> bool:
    """Execute a DML statement (INSERT / UPDATE / DELETE / CREATE / ALTER) against DuckDB."""
    rewritten = _rewrite_sql(sql)
    if rewritten is None:
        return True  # silently skip SET commands
    conn = get_conn()
    try:
        with _lock:
            conn.execute(rewritten)
        return True
    except Exception as exc:
        _log.warning("[local] exec failed context=%s sql=%s error=%s", context, rewritten[:200], exc)
        return False


def test_local_connection() -> tuple[bool, str]:
    try:
        conn = get_conn()
        with _lock:
            row = conn.execute("SELECT 'ok' AS status").fetchone()
        return True, f"DuckDB local mode ready at {_duck_path()}"
    except Exception as exc:
        return False, str(exc)


def local_table_name(fqn: str) -> str:
    """Public alias for external use."""
    return _fqn_to_local(fqn)
