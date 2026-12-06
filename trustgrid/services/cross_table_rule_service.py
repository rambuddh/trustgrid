"""
trustgrid/services/cross_table_rule_service.py
Validates and executes cross-table QA rules.

A cross-table rule is a full SELECT statement that JOINs two or more tables
to detect integrity violations.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from trustgrid.tg_config import CROSS_TABLE_RULES_TABLE
from trustgrid.tg_db import json_sql, qry, qry_exec, sql_bool, sql_quote
from trustgrid.services.framework_registry_service import persist_cross_table_assets

_log = logging.getLogger("trustgrid.cross_table")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cross_table_rules_table_exists(token: str, warehouse_id: str = "") -> bool:
    parts = [p.strip() for p in str(CROSS_TABLE_RULES_TABLE or "").split(".") if p.strip()]
    if len(parts) != 3:
        return False
    catalog, schema, table = parts
    try:
        df = qry(
            f"SHOW TABLES IN {catalog}.{schema}",
            token,
            warehouse_id,
            context="cross_table_rules_table_exists",
        )
        if df is None or df.empty:
            return False
        lowered = {str(c).lower(): c for c in df.columns}
        table_col = (
            lowered.get("tableName".lower())
            or lowered.get("tablename")
            or lowered.get("table_name")
            or next(iter(df.columns), None)
        )
        if not table_col:
            return False
        names = {str(v).strip().lower() for v in df[table_col].dropna().tolist()}
        return table.lower() in names
    except Exception:
        return False


_DANGEROUS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE|GRANT|REVOKE)\b",
    re.IGNORECASE,
)


def validate_cross_table_sql(sql: str) -> list[str]:
    errors: list[str] = []
    s = str(sql or "").strip()
    if not s:
        errors.append("SQL is empty.")
        return errors
    if not re.match(r"^\s*SELECT\b", s, re.IGNORECASE):
        errors.append("Cross-table rule SQL must start with SELECT.")
    if _DANGEROUS.search(s):
        errors.append("SQL contains disallowed DML/DDL keywords.")
    if not re.search(r"\bFROM\b", s, re.IGNORECASE):
        errors.append("SQL must contain at least one FROM clause.")
    return errors


def extract_involved_tables(sql: str) -> list[str]:
    pattern = r"\b([a-zA-Z_][a-zA-Z0-9_]*)\.([a-zA-Z_][a-zA-Z0-9_]*)\.([a-zA-Z_][a-zA-Z0-9_]*)\b"
    seen: list[str] = []
    for m in re.finditer(pattern, sql or ""):
        fqn = m.group(0)
        if fqn not in seen:
            seen.append(fqn)
    return seen


def execute_cross_table_rule(rule_row: dict, token: str, warehouse_id: str = "") -> dict[str, Any]:
    rule_expression = str(rule_row.get("rule_expression") or "").strip()
    params_raw = rule_row.get("parameters") or rule_row.get("params") or {}
    if isinstance(params_raw, str):
        try:
            params_raw = json.loads(params_raw)
        except Exception:
            params_raw = {}

    sql = rule_expression or str(params_raw.get("predicate_sql") or "").strip()
    errors = validate_cross_table_sql(sql)

    result_base = {
        "mapping_id": rule_row.get("mapping_id", ""),
        "rule_id": rule_row.get("rule_id", ""),
        "rule_name": rule_row.get("rule_name", "cross_table_rule"),
        "table_fqn": rule_row.get("table_fqn", ""),
        "column_name": rule_row.get("column_name", ""),
        "compute_mode": "sql_warehouse",
        "severity": rule_row.get("severity", "warning"),
        "query": sql,
        "involved_tables": extract_involved_tables(sql),
    }

    if errors:
        _log.warning("Cross-table rule SQL validation failed: %s", errors)
        return {**result_base, "status": "error", "failure_count": 0, "validation_error": "; ".join(errors)}

    count_sql = f"SELECT COUNT(*) AS failure_count FROM ({sql.rstrip(';')}) _violations"
    try:
        df = qry(count_sql, token, warehouse_id, context=f"cross_table:{rule_row.get('rule_id')}")
        failure_count = int(df.iloc[0]["failure_count"]) if df is not None and not df.empty else 0
    except Exception as exc:
        _log.warning("Cross-table rule execution failed: %s", exc)
        return {**result_base, "status": "error", "failure_count": 0, "validation_error": str(exc)}

    return {
        **result_base,
        "status": "passed" if failure_count == 0 else "failed",
        "failure_count": failure_count,
    }


def save_cross_table_rule(
    rule_name: str,
    rule_description: str,
    full_sql: str,
    token: str,
    warehouse_id: str = "",
    severity: str = "warning",
    rule_id: str = "",
    created_by: str = "app_user",
) -> str:
    cross_rule_id = str(uuid.uuid4())
    now = _now()
    involved_tables = extract_involved_tables(full_sql)
    qry_exec(
        f"""INSERT INTO {CROSS_TABLE_RULES_TABLE}
              (cross_rule_id, rule_id, rule_name, rule_description, involved_tables,
               full_sql, severity, category, is_active, created_by, created_at, updated_at)
            VALUES
              ({sql_quote(cross_rule_id)}, {sql_quote(rule_id)}, {sql_quote(rule_name)},
               {sql_quote(rule_description)}, {json_sql(involved_tables)},
               {sql_quote(full_sql)}, {sql_quote(severity)},
               'cross_table', {sql_bool(True)}, {sql_quote(created_by)}, {sql_quote(now)}, {sql_quote(now)})""",
        token, warehouse_id, context="save_cross_table_rule",
    )
    try:
        persist_cross_table_assets(
            rule_name=rule_name,
            rule_description=rule_description,
            full_sql=full_sql,
            involved_tables=involved_tables,
            severity=severity,
            source_rule_id=rule_id or "",
            token=token,
            warehouse_id=warehouse_id,
        )
    except Exception as exc:
        _log.debug("cross-table phase1 registry persistence skipped: %s", exc)
    return cross_rule_id


def list_cross_table_rules(token: str, warehouse_id: str = "", active_only: bool = True) -> pd.DataFrame:
    if not _cross_table_rules_table_exists(token=token, warehouse_id=warehouse_id):
        return pd.DataFrame()

    where = "WHERE is_active = TRUE" if active_only else ""
    return qry(
        f"SELECT * FROM {CROSS_TABLE_RULES_TABLE} {where} ORDER BY created_at DESC",
        token, warehouse_id, context="list_cross_table_rules",
    )
