
from __future__ import annotations

import json
import logging as _logging
import uuid
from datetime import datetime

import pandas as pd

from .tg_rule_compiler import render_failure_sql

from .tg_config import (
    AI_RECOMMENDATIONS_TABLE,
    AI_TABLE_PROFILE_TABLE,
    BASE_RULES_TABLE,
    ENTITY_RELATIONSHIPS_TABLE,
    FAILED_RECORDS_TABLE,
    FEEDBACK_TABLE,
    MAPPINGS_TABLE as RULE_MAPPING_TABLE,
    MONITOR_TABLE,
    RULE_DESIGN_HISTORY_TABLE,
    RULE_FAILURES_TABLE,
    RULE_INSTANCES_TABLE,
    RULE_LEARNING_STATE_TABLE,
    RULE_RUNS_TABLE,
    RULE_TEMPLATES_TABLE,
    RUNS_TABLE,
    RUN_RESULTS_TABLE,
    RULE_METRICS_TABLE,
    SUGGESTIONS_TABLE as AI_SUGGESTIONS_TABLE,
    TRIGGER_EVENTS_TABLE,
)

# Rule version history table — registered in migration.py
RULE_VERSIONS_TABLE = "trustgrid.qa_engine.qa_rule_versions"
try:
    from .tg_config import TG_CATALOG, TG_SCHEMA
    RULE_VERSIONS_TABLE = f"{TG_CATALOG}.{TG_SCHEMA}.qa_rule_versions"
except Exception:
    pass
from .tg_db import qry, qry_exec, uc_columns, uc_tables, discover_primary_keys

_log = _logging.getLogger("trustgrid")

RULE_CATEGORIES = [
    "not_null", "unique", "regex", "range", "accepted_values", "freshness",
    "length", "comparison", "custom_sql", "custom_pyspark", "custom",
    "cross_table",
]

_ALLOWED_SEVERITIES = {"critical", "warning", "info"}
_ALLOWED_MAPPING_STATUS = {"active", "inactive"}
_ALLOWED_RULE_CATEGORIES = {
    "not_null", "unique", "regex", "range", "accepted_values",
    "freshness", "length", "comparison", "custom_sql", "custom_pyspark", "custom",
    "cross_table",
}

def _safe_enum(value: str, allowed: set[str], default: str) -> str:
    v = str(value or "").strip().lower()
    return v if v in allowed else default

def _sanitize(value: str) -> str:
    return (value or "").replace("'", "''")

def _coerce_json_dict(value):
    if isinstance(value, dict):
        return value
    raw = str(value or '').strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


# ─────────────────────────────────────────────────────────────────────────────
# Rule Version History
# ─────────────────────────────────────────────────────────────────────────────

def _write_rule_version(
    rule_id: str,
    change_type: str,
    payload_before: dict,
    payload_after: dict,
    token: str,
    changed_by: str = "app_user",
) -> None:
    """Append a version record for a rule change. Fire-and-forget (never raises)."""
    try:
        now = datetime.utcnow().isoformat()
        # Get current max version for this rule
        df = qry(
            f"SELECT COALESCE(MAX(version_num), 0) AS max_v FROM {RULE_VERSIONS_TABLE} "
            f"WHERE rule_id = '{_sanitize(rule_id)}'",
            token,
        )
        version_num = int(df.iloc[0]["max_v"]) + 1 if not df.empty else 1
        vid = str(uuid.uuid4())
        before_s = _sanitize(json.dumps(payload_before))
        after_s  = _sanitize(json.dumps(payload_after))
        qry_exec(
            f"""INSERT INTO {RULE_VERSIONS_TABLE}
                (version_id, rule_id, version_num, change_type, changed_by,
                 payload_before, payload_after, changed_at)
                VALUES ('{vid}', '{_sanitize(rule_id)}', {version_num},
                        '{_sanitize(change_type)}', '{_sanitize(changed_by)}',
                        '{before_s}', '{after_s}', '{now}')""",
            token,
        )
    except Exception as exc:
        _log.debug("[version] skipped: %s", exc)


def br_version_history(rule_id: str, token: str, limit: int = 50) -> pd.DataFrame:
    """Return the version history for a rule, newest first."""
    try:
        return qry(
            f"""SELECT version_id, version_num, change_type, changed_by,
                       payload_before, payload_after, changed_at
                FROM {RULE_VERSIONS_TABLE}
                WHERE rule_id = '{_sanitize(rule_id)}'
                ORDER BY version_num DESC
                LIMIT {int(limit)}""",
            token,
        )
    except Exception:
        return pd.DataFrame()


def derive_logic_sql(payload: dict | None = None, *, expression: str = '', parameters=None, raw_ai_response=None) -> str:
    payload = dict(payload or {})
    params = _coerce_json_dict(parameters)
    raw = _coerce_json_dict(raw_ai_response)
    raw_params = _coerce_json_dict(raw.get('params'))
    payload_params = _coerce_json_dict(payload.get('params'))
    for source in (payload_params, raw_params, params):
        for key in ('predicate_sql', 'sql_expression', 'sql_logic', 'logic_sql'):
            val = str(source.get(key) or '').strip()
            if val and val.upper() != 'TRUE = FALSE':
                return val
    for key in ('logic_sql', 'sql_logic', 'suggested_expression', 'rule_expression'):
        val = str(payload.get(key) or '').strip()
        if val and val.upper() != 'TRUE = FALSE':
            return val
    val = str(expression or '').strip()
    return '' if not val or val.upper() == 'TRUE = FALSE' else val


def logic_sql_for_rule_row(row: dict | None) -> str:
    row = dict(row or {})
    sql_logic = derive_logic_sql(
        row,
        expression=str(row.get('rule_expression') or ''),
        parameters=row.get('parameters'),
        raw_ai_response=row.get('raw_ai_response'),
    )
    if sql_logic:
        return sql_logic
    return str(row.get('rule_expression') or '').strip()


def display_sql_for_rule_row(row: dict | None, mapping_row: dict | None = None, token: str = '', warehouse_id: str = '') -> str:
    row = dict(row or {})
    mapping_row = dict(mapping_row or {})
    explicit = logic_sql_for_rule_row(row)
    if explicit and 'select ' in explicit.lower() and '<' not in explicit and explicit.upper() != 'TRUE = FALSE':
        return explicit
    table_fqn = str(mapping_row.get('table_fqn') or '')
    if not table_fqn and mapping_row.get('catalog_name') and mapping_row.get('schema_name') and mapping_row.get('table_name'):
        table_fqn = f"{mapping_row.get('catalog_name')}.{mapping_row.get('schema_name')}.{mapping_row.get('table_name')}"
    column_name = str(mapping_row.get('column_name') or row.get('column_name') or '')
    params = _coerce_json_dict(row.get('parameters'))
    if not table_fqn or not column_name:
        return explicit
    pk_columns = discover_primary_keys(table_fqn, token, warehouse_id)
    return render_failure_sql(str(row.get('category') or row.get('rule_type') or ''), table_fqn, column_name, pk_columns, params, explicit) or explicit


def validate_rule(payload: dict) -> list:
    errors = []
    if not (payload.get("rule_description") or "").strip():
        errors.append("Rule description is required")
    if not (payload.get("rule_expression") or "").strip():
        errors.append("PySpark expression is required")
    expr = payload.get("rule_expression", "")
    if any(bad in expr for bad in ["spark.sql", "df.filter", "__import__", "exec(", "eval("]):
        errors.append("Expression must use col() syntax only")
    if payload.get("severity") not in ("critical", "warning", "info", None, ""):
        errors.append("Severity must be critical, warning, or info")
    return errors


def validate_mapping(payload: dict) -> list:
    errors = []
    for f in ("rule_id", "catalog_name", "schema_name", "table_name", "column_name"):
        if not (payload.get(f) or "").strip():
            errors.append(f"{f} is required")
    return errors


def br_list(token: str, search: str = None, rule_type: str = None, severity: str = None, category: str = None, warehouse_id: str = ""):
    sql = f"""
        SELECT rule_id, rule_name, rule_type, category, rule_expression, parameters,
               rule_description, severity, rule_source, version, tags,
               confidence_score, created_at, created_by, is_active, is_deleted
        FROM   {BASE_RULES_TABLE}
        WHERE  is_deleted = false
        ORDER  BY created_at DESC
    """
    df = qry(sql, token, warehouse_id)
    if df.empty:
        return df
    if search:
        mask = (
            df.get("rule_name", pd.Series(dtype=str)).astype(str).str.contains(search, case=False, na=False)
            | df.get("rule_description", pd.Series(dtype=str)).astype(str).str.contains(search, case=False, na=False)
            | df.get("tags", pd.Series(dtype=str)).astype(str).str.contains(search, case=False, na=False)
        )
        df = df[mask]
    if rule_type:
        df = df[df.get("rule_type", "") == rule_type]
    if severity:
        df = df[df.get("severity", "") == severity]
    if category:
        df = df[df.get("category", "") == category]
    return df


def br_list_with_stats(token: str, search: str = None, rule_type: str = None, severity: str = None, category: str = None, warehouse_id: str = ""):
    rules = br_list(token, search=search, rule_type=rule_type, severity=severity, category=category, warehouse_id=warehouse_id)
    maps = map_list(token, warehouse_id=warehouse_id)
    if rules.empty:
        return rules
    if maps.empty:
        rules["total_mappings"] = 0
        rules["active_mappings"] = 0
        rules["mapped_tables"] = 0
        rules["mapped_columns"] = 0
        return rules
    group = maps.groupby("rule_id").agg(
        total_mappings=("mapping_id", "count"),
        active_mappings=("effective_status", lambda s: int((s == "active").sum())),
        mapped_tables=("table_fqn", pd.Series.nunique),
        mapped_columns=("mapping_id", "count"),
    ).reset_index()
    merged = rules.merge(group, on="rule_id", how="left")
    for col in ["total_mappings", "active_mappings", "mapped_tables", "mapped_columns"]:
        merged[col] = merged[col].fillna(0).astype(int)
    return merged.sort_values(["is_active", "active_mappings", "total_mappings", "rule_name"], ascending=[False, False, False, True])


def br_find_existing(payload: dict, token: str) -> str | None:
    name = _sanitize(str(payload.get("rule_name", "") or ""))
    expr = _sanitize(str(payload.get("rule_expression", "") or ""))
    category = _sanitize(str(payload.get("category", "") or ""))
    if not (name and expr and category):
        return None
    sql = f"""
        SELECT rule_id
        FROM {BASE_RULES_TABLE}
        WHERE is_deleted = false
          AND lower(rule_name) = lower('{name}')
          AND lower(category) = lower('{category}')
          AND lower(rule_expression) = lower('{expr}')
        ORDER BY created_at DESC
        LIMIT 1
    """
    df = qry(sql, token)
    if df.empty:
        return None
    return str(df.iloc[0].get('rule_id') or '') or None


def br_create(payload: dict, token: str) -> tuple:
    existing = br_find_existing(payload, token)
    if existing:
        return True, existing, False

    rid = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    p = {k: _sanitize(str(v or "")) for k, v in payload.items()}
    conf = float(payload.get("confidence_score", 0.0))
    p["severity"] = _safe_enum(p.get("severity", "warning"), _ALLOWED_SEVERITIES, "warning")
    p["category"] = _safe_enum(p.get("category", "custom"), _ALLOWED_RULE_CATEGORIES, "custom")

    sql = f"""
    INSERT INTO {BASE_RULES_TABLE}
      (rule_id,rule_name,rule_type,category,rule_expression,rule_description,
       severity,rule_source,is_active,is_deleted,version,tags,parameters,
       confidence_score,ai_suggestion_id,created_at,created_by,updated_at,updated_by)
    VALUES
      ('{rid}','{p.get("rule_name","Unnamed")}','{p.get("rule_type","business")}',
       '{p.get("category","custom")}','{p.get("rule_expression","")}',
       '{p.get("rule_description","")}','{p.get("severity","warning")}',
       '{p.get("rule_source","manual")}',
       true,false,1,'{p.get("tags","")}','{p.get("parameters","{}")}',
       {conf},NULL,'{now}','app_user','{now}','app_user')
    """

    ok = qry_exec(sql, token)
    if ok:
        _write_rule_version(
            rid, "created", {},
            {"rule_name": p.get("rule_name"), "rule_type": p.get("rule_type"),
             "severity": p.get("severity"), "rule_expression": p.get("rule_expression")},
            token,
        )
    return (True, rid, True) if ok else (False, "INSERT failed — check warehouse connection and permissions", False)


def br_update_definition(rule_id: str, rule_description: str, rule_expression: str, token: str) -> bool:
    # Snapshot before state
    before_df = qry(
        f"SELECT rule_description, rule_expression FROM {BASE_RULES_TABLE} "
        f"WHERE rule_id='{_sanitize(rule_id)}' AND is_deleted=false",
        token,
    )
    before = before_df.iloc[0].to_dict() if not before_df.empty else {}

    now = datetime.utcnow().isoformat()
    sql = f"""
    UPDATE {BASE_RULES_TABLE}
    SET rule_description='{_sanitize(rule_description)}',
        rule_expression='{_sanitize(rule_expression)}',
        updated_at='{now}',
        updated_by='app_user'
    WHERE rule_id='{_sanitize(rule_id)}' AND is_deleted=false
    """
    ok = bool(qry_exec(sql, token))
    if ok:
        _write_rule_version(
            rule_id, "updated", before,
            {"rule_description": rule_description, "rule_expression": rule_expression},
            token,
        )
    return ok

def br_set_active(rule_ids: list[str], is_active: bool, token: str) -> tuple[int, str]:
    ids = [f"'{_sanitize(r)}'" for r in rule_ids if (r or "").strip()]
    if not ids:
        return 0, "No rules selected"
    now = datetime.utcnow().isoformat()
    change_type = "activated" if is_active else "deactivated"
    ok = qry_exec(
        f"UPDATE {BASE_RULES_TABLE} SET is_active={str(is_active).lower()}, updated_at='{now}' "
        f"WHERE rule_id IN ({', '.join(ids)}) AND is_deleted=false",
        token,
    )
    if ok:
        for raw_id in rule_ids:
            rid = (raw_id or "").strip()
            if rid:
                _write_rule_version(rid, change_type, {"is_active": not is_active},
                                    {"is_active": is_active}, token)
    return (len(ids), "") if ok else (0, "Update failed")


def br_soft_delete(rule_ids: list[str], token: str) -> tuple[int, str]:
    ids = [f"'{_sanitize(r)}'" for r in rule_ids if (r or "").strip()]
    if not ids:
        return 0, "No rules selected"
    now = datetime.utcnow().isoformat()
    ok_rules = qry_exec(
        f"UPDATE {BASE_RULES_TABLE} SET is_deleted=true, is_active=false, updated_at='{now}' "
        f"WHERE rule_id IN ({', '.join(ids)}) AND is_deleted=false",
        token,
    )
    ok_maps = qry_exec(
        f"UPDATE {RULE_MAPPING_TABLE} SET is_deleted=true, mapping_status='inactive', updated_at='{now}' "
        f"WHERE rule_id IN ({', '.join(ids)}) AND is_deleted=false",
        token,
    )
    ok = bool(ok_rules) and bool(ok_maps)
    if ok:
        for raw_id in rule_ids:
            rid = (raw_id or "").strip()
            if rid:
                _write_rule_version(rid, "deleted", {"is_deleted": False},
                                    {"is_deleted": True}, token)
    return (len(ids), "") if ok else (0, "Delete failed")


def map_list(token: str, rule_filter: str = None, table_filter: str = None, col_filter: str = None, status_filter: str = None, warehouse_id: str = ""):
    sql = f"""
        SELECT m.mapping_id, m.rule_id, m.catalog_name, m.schema_name,
               m.table_name, m.column_name, m.mapping_status, m.is_deleted,
               m.assigned_at, m.assigned_by, m.notes,
               m.override_severity, m.override_expression,
               b.rule_name, b.rule_type, b.category, b.rule_expression, b.parameters, b.is_active AS rule_active,
               COALESCE(m.override_severity, b.severity) AS effective_severity,
               b.rule_description
        FROM   {RULE_MAPPING_TABLE} m
        JOIN   {BASE_RULES_TABLE} b ON m.rule_id = b.rule_id
        WHERE  m.is_deleted = false AND b.is_deleted = false
        ORDER  BY m.assigned_at DESC
    """
    df = qry(sql, token, warehouse_id)
    if df.empty:
        return df
    df["table_fqn"] = df["catalog_name"].astype(str) + "." + df["schema_name"].astype(str) + "." + df["table_name"].astype(str)
    df["effective_status"] = df.apply(
        lambda r: "active" if str(r.get("mapping_status", "")).lower() == "active" and bool(r.get("rule_active")) else "inactive",
        axis=1,
    )
    if rule_filter:
        df = df[df.get("rule_name", pd.Series(dtype=str)).astype(str).str.contains(rule_filter, case=False, na=False)]
    if table_filter:
        table_mask = df["table_fqn"].astype(str).str.contains(table_filter, case=False, na=False) | df.get("table_name", pd.Series(dtype=str)).astype(str).str.contains(table_filter, case=False, na=False)
        df = df[table_mask]
    if col_filter:
        df = df[df.get("column_name", pd.Series(dtype=str)).astype(str).str.contains(col_filter, case=False, na=False)]
    if status_filter:
        df = df[df.get("effective_status", "") == status_filter]
    return df




def map_scope_for_tables(token: str, table_fqns: list[str] | None = None, only_active: bool = True):
    df = map_list(token)
    if df.empty:
        return df
    selected = [str(x) for x in (table_fqns or []) if str(x).strip()]
    if selected:
        df = df[df["table_fqn"].astype(str).isin(selected)]
    if only_active and "effective_status" in df.columns:
        df = df[df["effective_status"].astype(str) == "active"]
    return df


def derive_rule_ids_from_mappings(mapping_df: pd.DataFrame) -> list[str]:
    if mapping_df is None or getattr(mapping_df, "empty", True):
        return []
    return sorted({str(x) for x in mapping_df.get("rule_id", pd.Series(dtype=str)).tolist() if str(x).strip()})
def map_exists(rule_id: str, catalog: str, schema: str, table: str, column: str, token: str) -> bool:
    sql = f"""
        SELECT COUNT(*) AS cnt FROM {RULE_MAPPING_TABLE}
        WHERE rule_id='{_sanitize(rule_id)}' AND catalog_name='{_sanitize(catalog)}'
          AND schema_name='{_sanitize(schema)}' AND table_name='{_sanitize(table)}'
          AND column_name='{_sanitize(column)}' AND is_deleted=false
    """
    df = qry(sql, token)
    return (not df.empty) and (int(df.iloc[0].get("cnt", 0)) > 0)


def map_create(mapping: dict, token: str) -> tuple:
    mid = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    m = {k: _sanitize(str(v or "")) for k, v in mapping.items()}
    ov_sev = f"'{m.get('override_severity','')}'" if mapping.get("override_severity") else "NULL"
    sql = f"""
    INSERT INTO {RULE_MAPPING_TABLE}
      (mapping_id,rule_id,catalog_name,schema_name,table_name,column_name,
       mapping_status,is_deleted,override_severity,override_expression,
       notes,assigned_at,assigned_by,updated_at,updated_by)
    VALUES
      ('{mid}','{m["rule_id"]}','{m["catalog_name"]}','{m["schema_name"]}',
       '{m["table_name"]}','{m["column_name"]}',
       'active',false,{ov_sev},NULL,
       '{m.get("notes","")}','{now}','app_user','{now}','app_user')
    """
    ok = qry_exec(sql, token)
    return (True, mid) if ok else (False, "INSERT failed")


def map_bulk_create(mappings: list, token: str) -> tuple:
    ok_count, errors = 0, []
    for m in mappings:
        if map_exists(m["rule_id"], m["catalog_name"], m["schema_name"], m["table_name"], m["column_name"], token):
            errors.append(f"Duplicate skipped: {m['table_name']}.{m['column_name']}")
            continue
        ok, res = map_create(m, token)
        if ok:
            ok_count += 1
        else:
            errors.append(f"Failed {m.get('column_name','?')}: {res}")
    return ok_count, errors


def map_set_status(mapping_ids: list[str], status: str, token: str) -> tuple[int, str]:
    ids = [f"'{_sanitize(m)}'" for m in mapping_ids if (m or "").strip()]
    if not ids:
        return 0, "No mappings selected"
    now = datetime.utcnow().isoformat()
    status = _safe_enum(status, _ALLOWED_MAPPING_STATUS, "inactive")
    ok = qry_exec(
        f"UPDATE {RULE_MAPPING_TABLE} SET mapping_status='{_sanitize(status)}', updated_at='{now}' "
        f"WHERE mapping_id IN ({', '.join(ids)}) AND is_deleted=false",
        token,
    )
    return (len(ids), "") if ok else (0, "Update failed")


def ai_save_suggestion(s: dict, token: str) -> str:
    if suggestion_exists(
        s.get("session_context", ""),
        s.get("rule_name", ""),
        s.get("rule_type", ""),
        s.get("column_name", ""),
        token,
    ):
        return ""    
    sid = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    p = {k: _sanitize(str(v or "")) for k, v in s.items()}
    conf = float(s.get("confidence_score", 0.0))
    p["severity"] = _safe_enum(p.get("severity", "warning"), _ALLOWED_SEVERITIES, "warning")
    p["rule_type"] = _safe_enum(p.get("rule_type", "custom"), _ALLOWED_RULE_CATEGORIES, "custom")
    qry_exec(f"""
    INSERT INTO {AI_SUGGESTIONS_TABLE}
      (suggestion_id,session_context,column_name,data_type,
       suggested_rule_name,suggested_expression,suggested_description,
       suggested_severity,suggested_category,confidence_score,
       approval_status,approved_base_rule_id,created_at,reviewed_at,reviewed_by,raw_ai_response)
    VALUES
      ('{sid}','{p.get("session_context","")}','{p.get("column_name","")}',
       '{p.get("data_type","")}','{p.get("rule_name","")}',
       '{p.get("rule_expression","")}','{p.get("rule_description","")}',
       '{p.get("severity","warning")}','{p.get("rule_type","custom")}',
       {conf},'{p.get("approval_status","review")}',NULL,'{now}',NULL,NULL,
       '{_sanitize(json.dumps(s))}')
    """, token)
    return sid


def suggestions_list(token: str, approval_status: str | None = None, warehouse_id: str = ""):
    df = qry(
        f"""
        SELECT suggestion_id, session_context, column_name, data_type,
               suggested_rule_name, suggested_expression, suggested_description,
               suggested_severity, suggested_category, confidence_score,
               approval_status, approved_base_rule_id, created_at, reviewed_at,
               reviewed_by, raw_ai_response
        FROM {AI_SUGGESTIONS_TABLE}
        ORDER BY created_at DESC
        """,
        token,
        warehouse_id,
    )
    if df.empty:
        return df
    df["rule_name"] = df["suggested_rule_name"]
    df["rule_description"] = df["suggested_description"]
    df["severity"] = df["suggested_severity"]
    df["rule_type"] = df["suggested_category"]
    df["logic_sql"] = df.apply(lambda r: derive_logic_sql(r.to_dict(), expression=str(r.get("suggested_expression") or ""), raw_ai_response=r.get("raw_ai_response")), axis=1)
    if approval_status:
        df = df[df["approval_status"].astype(str) == approval_status]
    return df




def suggestion_rows(suggestion_ids: list[str], token: str):
    ids = [f"'{_sanitize(s)}'" for s in suggestion_ids if (s or "").strip()]
    if not ids:
        return pd.DataFrame()
    sql = f"""
        SELECT suggestion_id, session_context, column_name, data_type,
               suggested_rule_name, suggested_expression, suggested_description,
               suggested_severity, suggested_category, confidence_score,
               approval_status, approved_base_rule_id, created_at, reviewed_at,
               reviewed_by, raw_ai_response
        FROM {AI_SUGGESTIONS_TABLE}
        WHERE suggestion_id IN ({', '.join(ids)})
        ORDER BY created_at DESC
    """
    df = qry(sql, token)
    if df.empty:
        return df
    df["rule_name"] = df["suggested_rule_name"]
    df["rule_description"] = df["suggested_description"]
    df["severity"] = df["suggested_severity"]
    df["rule_type"] = df["suggested_category"]
    return df


def promote_suggestions(suggestion_ids: list[str], token: str, mode: str = "rules_only") -> tuple[int, int, str]:
    df = suggestion_rows(suggestion_ids, token)
    if df.empty:
        return 0, 0, "No suggestions selected"

    rules_created = 0
    rules_existing = 0
    mappings_created = 0

    for _, row in df.iterrows():
        payload = {
            "rule_name": row.get("rule_name", "unnamed_rule"),
            "rule_type": "review_promoted",
            "category": row.get("rule_type", "custom"),
            "rule_expression": derive_logic_sql(row.to_dict(), expression=str(row.get("suggested_expression") or ""), raw_ai_response=row.get("raw_ai_response")) or row.get("suggested_expression", ""),
            "rule_description": row.get("rule_description", ""),
            "severity": row.get("severity", "warning"),
            "rule_source": "review_promotion",
            "tags": "",
            "confidence_score": float(row.get("confidence_score", 0.7) or 0.7),
        }

        ok, rid, created_new = br_create(payload, token)
        if not ok:
            continue

        if created_new:
            rules_created += 1
        else:
            rules_existing += 1

        if mode == "activate":
            fqn = str(row.get("session_context") or "")
            parts = fqn.split(".")
            if len(parts) == 3:
                count, errs = map_bulk_create([{
                    "rule_id": rid,
                    "catalog_name": parts[0],
                    "schema_name": parts[1],
                    "table_name": parts[2],
                    "column_name": row.get("column_name") or "_table_level",
                    "notes": "Activated from Review Suggestions",
                    "override_severity": row.get("severity", "warning"),
                }], token)
                mappings_created += count

    if mode == "activate":
        suggestions_update_status(suggestion_ids, "activated", token)
    else:
        suggestions_update_status(suggestion_ids, "approved", token)

    msg = f"Added {rules_created} new rule(s)"
    if rules_existing:
        msg += f"; {rules_existing} already existed"
    if mappings_created:
        msg += f"; {mappings_created} mapping(s) created"

    return rules_created, mappings_created, msg


def monitoring_set_active(table_names: list[str], is_monitored: bool, token: str) -> tuple[int, str]:
    names = [f"'{_sanitize(t)}'" for t in table_names if (t or "").strip()]
    if not names:
        return 0, "No tables selected"
    now = datetime.utcnow().isoformat()
    ok = qry_exec(
        f"UPDATE {MONITOR_TABLE} SET is_monitored={str(is_monitored).lower()}, updated_at='{now}' "
        f"WHERE table_name IN ({', '.join(names)})",
        token,
    )
    return (len(names), "") if ok else (0, "Update failed")


def suggestions_update_status(suggestion_ids: list[str], status: str, token: str, reviewed_by: str = "app_user"):
    ids = [f"'{_sanitize(s)}'" for s in suggestion_ids if (s or "").strip()]
    if not ids:
        return 0, "No suggestions selected"
    now = datetime.utcnow().isoformat()
    ok = qry_exec(
        f"UPDATE {AI_SUGGESTIONS_TABLE} SET approval_status='{_sanitize(status)}', "
        f"reviewed_at='{now}', reviewed_by='{_sanitize(reviewed_by)}' "
        f"WHERE suggestion_id IN ({', '.join(ids)})",
        token,
    )
    return (len(ids), "") if ok else (0, "Update failed")


def recursive_suggest_mappings(rule_id: str, catalog: str, schema: str, token: str) -> list:
    df = qry(
        f"SELECT * FROM {BASE_RULES_TABLE} WHERE rule_id='{_sanitize(rule_id)}' AND is_deleted=false",
        token,
    )
    if df.empty:
        return []
    rule = df.iloc[0].to_dict()
    rule_cat = (rule.get("category") or "").lower()
    candidates = []
    for table in uc_tables(catalog, schema, token):
        fqn = f"{catalog}.{schema}.{table}"
        for col in uc_columns(fqn, token):
            col_name = col["name"].lower()
            data_type = col["type"].lower()
            reason = None
            if rule_cat == "not_null":
                reason = "not_null applies to most important columns"
            elif rule_cat == "unique" and any(kw in col_name for kw in ("id", "key", "uuid", "pk")):
                reason = "column name suggests unique identifier"
            elif rule_cat == "range" and any(t in data_type for t in ("int", "bigint", "double", "float", "decimal", "numeric")):
                reason = f"range check applies to numeric type {col['type']}"
            elif rule_cat == "regex" and "string" in data_type:
                reason = "format check applies to string column"
            elif rule_cat == "freshness" and ("date" in col_name or "timestamp" in data_type):
                reason = "freshness check matches date/timestamp"
            elif rule_cat == "accepted_values" and "string" in data_type:
                reason = "accepted_values check on string column"
            if reason:
                candidates.append({
                    "rule_id": rule_id,
                    "rule_name": rule.get("rule_name", ""),
                    "catalog": catalog,
                    "schema": schema,
                    "table": table,
                    "fqn": fqn,
                    "column_name": col["name"],
                    "data_type": col["type"],
                    "match_reason": reason,
                    "already_mapped": map_exists(rule_id, catalog, schema, table, col["name"], token),
                })
    return candidates


def bootstrap_tables(token: str = "", warehouse_id: str = "") -> None:
    ddls = {
        "base_rules": f"""
            CREATE TABLE IF NOT EXISTS {BASE_RULES_TABLE} (
                rule_id STRING NOT NULL,
                rule_name STRING NOT NULL,
                rule_type STRING NOT NULL,
                category STRING NOT NULL,
                rule_expression STRING NOT NULL,
                rule_description STRING,
                severity STRING NOT NULL,
                rule_source STRING,
                is_active BOOLEAN NOT NULL,
                is_deleted BOOLEAN NOT NULL,
                version INT NOT NULL,
                tags STRING,
                parameters STRING,
                confidence_score DOUBLE,
                ai_suggestion_id STRING,
                created_at STRING,
                created_by STRING,
                updated_at STRING,
                updated_by STRING
            ) USING DELTA
        """,
        "rule_column_mapping": f"""
            CREATE TABLE IF NOT EXISTS {RULE_MAPPING_TABLE} (
                mapping_id STRING NOT NULL,
                rule_id STRING NOT NULL,
                catalog_name STRING NOT NULL,
                schema_name STRING NOT NULL,
                table_name STRING NOT NULL,
                column_name STRING NOT NULL,
                mapping_status STRING NOT NULL,
                is_deleted BOOLEAN NOT NULL,
                override_severity STRING,
                override_expression STRING,
                notes STRING,
                assigned_at STRING,
                assigned_by STRING,
                updated_at STRING,
                updated_by STRING
            ) USING DELTA
        """,
        "monitored_tables": f"""
            CREATE TABLE IF NOT EXISTS {MONITOR_TABLE} (
                table_fqn STRING,
                table_name STRING NOT NULL,
                display_name STRING,
                is_monitored BOOLEAN,
                added_at STRING,
                updated_at STRING,
                criticality STRING,
                check_frequency STRING,
                trigger_mode STRING,
                activation_mode STRING,
                active_rule_count INT,
                run_strategy STRING,
                cdf_enabled BOOLEAN,
                priority INT,
                last_seen_version BIGINT,
                last_processed_version BIGINT,
                last_operation STRING,
                last_event_ts TIMESTAMP,
                last_run_at TIMESTAMP
            ) USING DELTA
        """,
        "ai_feedback_memory": f"""
            CREATE TABLE IF NOT EXISTS {FEEDBACK_TABLE} (
                event_id STRING,
                table_fqn STRING,
                rule_name STRING,
                original_prompt STRING,
                generated_payload STRING,
                final_payload STRING,
                status STRING,
                reason STRING,
                created_at STRING
            ) USING DELTA
        """,
        "ai_rule_suggestions": f"""
            CREATE TABLE IF NOT EXISTS {AI_SUGGESTIONS_TABLE} (
                suggestion_id STRING NOT NULL,
                session_context STRING,
                column_name STRING,
                data_type STRING,
                suggested_rule_name STRING,
                suggested_expression STRING,
                suggested_description STRING,
                suggested_severity STRING,
                suggested_category STRING,
                confidence_score DOUBLE,
                approval_status STRING,
                approved_base_rule_id STRING,
                created_at STRING,
                reviewed_at STRING,
                reviewed_by STRING,
                raw_ai_response STRING
            ) USING DELTA
        """,
        "qa_run_history": f"""
            CREATE TABLE IF NOT EXISTS {RUNS_TABLE} (
                run_id STRING NOT NULL,
                run_mode STRING,
                scope_json STRING,
                requested_at STRING,
                requested_by STRING,
                status STRING,
                total_checks INT,
                passed_checks INT,
                failed_checks INT,
                details_json STRING,
                compute_mode STRING,
                change_status STRING,
                scope_key STRING,
                external_run_id STRING,
                status_message STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        "qa_run_results": f"""
            CREATE TABLE IF NOT EXISTS {RUN_RESULTS_TABLE} (
                result_id STRING NOT NULL,
                run_id STRING,
                rule_id STRING,
                mapping_id STRING,
                table_fqn STRING,
                column_name STRING,
                rule_name STRING,
                status STRING,
                failure_count BIGINT,
                query_text STRING,
                metric_date STRING,
                compute_mode STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        "qa_rule_metrics_daily": f"""
            CREATE TABLE IF NOT EXISTS {RULE_METRICS_TABLE} (
                metric_id STRING NOT NULL,
                metric_date STRING,
                run_id STRING,
                rule_id STRING,
                mapping_id STRING,
                rule_name STRING,
                table_fqn STRING,
                column_name STRING,
                checked_count BIGINT,
                failed_count BIGINT,
                pass_rate DOUBLE,
                status STRING,
                compute_mode STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        "qa_failed_records": f"""
            CREATE TABLE IF NOT EXISTS {FAILED_RECORDS_TABLE} (
                failure_id STRING NOT NULL,
                run_id STRING,
                result_id STRING,
                rule_id STRING,
                mapping_id STRING,
                table_fqn STRING,
                column_name STRING,
                failed_at STRING,
                business_key STRING,
                failed_row_json STRING,
                failure_reason STRING,
                query_text STRING,
                severity STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        "qa_trigger_events": f"""
            CREATE TABLE IF NOT EXISTS {TRIGGER_EVENTS_TABLE} (
                trigger_event_id STRING NOT NULL,
                table_fqn STRING,
                detected_version BIGINT,
                previous_processed_version BIGINT,
                operation_type STRING,
                trigger_mode STRING,
                trigger_status STRING,
                run_id STRING,
                error_message STRING,
                created_at STRING
            ) USING DELTA
        """,
        "qa_ai_table_profiles": f"""
            CREATE TABLE IF NOT EXISTS {AI_TABLE_PROFILE_TABLE} (
                profile_id STRING NOT NULL,
                table_fqn STRING,
                profile_version INT,
                profile_json STRING,
                drift_summary_json STRING,
                quality_risk_score INT,
                updated_at STRING,
                created_at STRING
            ) USING DELTA
        """,
        "qa_ai_rule_recommendations": f"""
            CREATE TABLE IF NOT EXISTS {AI_RECOMMENDATIONS_TABLE} (
                recommendation_id STRING NOT NULL,
                table_fqn STRING,
                rule_name STRING,
                rule_type STRING,
                column_name STRING,
                rule_expression STRING,
                explanation STRING,
                confidence DOUBLE,
                complexity STRING,
                recommendation_status STRING,
                user_feedback STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        "qa_rule_design_history": f"""
            CREATE TABLE IF NOT EXISTS {RULE_DESIGN_HISTORY_TABLE} (
                history_id STRING NOT NULL,
                table_fqn STRING,
                target_columns_json STRING,
                original_context_json STRING,
                reviewed_context_json STRING,
                generated_rules_json STRING,
                selected_rules_json STRING,
                rejected_rules_json STRING,
                feedback_json STRING,
                readiness_score INT,
                created_at STRING,
                created_by STRING
            ) USING DELTA
        """,
        "qa_rule_templates": f"""
            CREATE TABLE IF NOT EXISTS {RULE_TEMPLATES_TABLE} (
                template_id STRING NOT NULL,
                template_key STRING,
                name STRING,
                rule_type STRING,
                description STRING,
                parameters_json STRING,
                ai_generated BOOLEAN,
                confidence_score DOUBLE,
                domain STRING,
                layer STRING,
                status STRING,
                source STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        "qa_rule_instances": f"""
            CREATE TABLE IF NOT EXISTS {RULE_INSTANCES_TABLE} (
                instance_id STRING NOT NULL,
                instance_key STRING,
                template_id STRING,
                catalog_name STRING,
                schema_name STRING,
                table_name STRING,
                column_name STRING,
                status STRING,
                thresholds_json STRING,
                source_rule_id STRING,
                source_mapping_id STRING,
                created_at STRING,
                updated_at STRING,
                last_approved_by STRING,
                last_approved_at STRING
            ) USING DELTA
        """,
        "qa_rule_runs": f"""
            CREATE TABLE IF NOT EXISTS {RULE_RUNS_TABLE} (
                rule_run_id STRING NOT NULL,
                run_id STRING,
                instance_id STRING,
                run_timestamp STRING,
                delta_version BIGINT,
                status STRING,
                failed_count BIGINT,
                total_count BIGINT,
                table_fqn STRING,
                column_name STRING,
                source_rule_id STRING,
                source_mapping_id STRING,
                query_text STRING,
                compute_mode STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        "qa_rule_failures": f"""
            CREATE TABLE IF NOT EXISTS {RULE_FAILURES_TABLE} (
                failure_id STRING NOT NULL,
                run_id STRING,
                rule_run_id STRING,
                instance_id STRING,
                primary_keys_json STRING,
                failure_reason STRING,
                snapshot_json STRING,
                table_fqn STRING,
                column_name STRING,
                source_rule_id STRING,
                source_mapping_id STRING,
                created_at STRING
            ) USING DELTA
        """,
        "qa_rule_learning_state": f"""
            CREATE TABLE IF NOT EXISTS {RULE_LEARNING_STATE_TABLE} (
                instance_id STRING NOT NULL,
                baseline_metrics_json STRING,
                drift_score DOUBLE,
                noise_score DOUBLE,
                last_updated STRING,
                auto_tuned_thresholds_json STRING,
                last_run_status STRING,
                last_failure_rate DOUBLE,
                run_count BIGINT,
                failure_events BIGINT
            ) USING DELTA
        """,
        "qa_entity_relationships": f"""
            CREATE TABLE IF NOT EXISTS {ENTITY_RELATIONSHIPS_TABLE} (
                relationship_id STRING NOT NULL,
                relationship_key STRING,
                left_table STRING,
                left_column STRING,
                right_table STRING,
                right_column STRING,
                join_condition STRING,
                relationship_type STRING,
                confidence_score DOUBLE,
                evidence STRING,
                status STRING,
                source STRING,
                created_by STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
    }
    for name, ddl in ddls.items():
        ok = qry_exec(ddl, token, warehouse_id)
        if ok:
            _log.info("Table %s OK", name)
        else:
            _log.warning("Could not create table %s (may not have warehouse yet)", name)

def suggestion_exists(session_context: str, rule_name: str, rule_type: str, column_name: str, token: str) -> bool:
    sql = f"""
        SELECT COUNT(*) AS cnt
        FROM {AI_SUGGESTIONS_TABLE}
        WHERE lower(session_context) = lower('{_sanitize(session_context)}')
          AND lower(suggested_rule_name) = lower('{_sanitize(rule_name)}')
          AND lower(suggested_category) = lower('{_sanitize(rule_type)}')
          AND lower(COALESCE(column_name, '')) = lower('{_sanitize(column_name or "")}')
          AND approval_status IN ('review', 'valid', 'approved', 'activated')
    """
    df = qry(sql, token)
    return (not df.empty) and int(df.iloc[0].get("cnt", 0)) > 0

def existing_suggestion_keys(session_context: str, token: str) -> set[tuple[str, str, str]]:
    df = qry(
        f"""
        SELECT suggested_category, column_name, raw_ai_response
        FROM {AI_SUGGESTIONS_TABLE}
        WHERE lower(session_context) = lower('{_sanitize(session_context)}')
          AND approval_status IN ('review', 'valid', 'approved', 'activated')
        """,
        token,
    )
    keys: set[tuple[str, str, str]] = set()
    if df.empty:
        return keys

    for _, row in df.iterrows():
        params_key = "{}"
        raw = row.get("raw_ai_response")
        if raw:
            try:
                parsed = json.loads(raw) if isinstance(raw, str) else raw
                params_key = json.dumps(parsed.get("params", {}) or {}, sort_keys=True)
            except Exception:
                params_key = "{}"

        keys.add((
            str(row.get("suggested_category", "")).strip().lower(),
            str(row.get("column_name", "")).strip().lower(),
            params_key,
        ))
    return keys

def save_rule_design_history(payload: dict, token: str) -> bool:
    history_id = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    sql = f"""
    INSERT INTO {RULE_DESIGN_HISTORY_TABLE}
      (history_id, table_fqn, target_columns_json, original_context_json, reviewed_context_json,
       generated_rules_json, selected_rules_json, rejected_rules_json, feedback_json,
       readiness_score, created_at, created_by)
    VALUES
      ('{history_id}',
       '{_sanitize(payload.get("table_fqn", ""))}',
       '{_sanitize(json.dumps(payload.get("target_columns", [])))}',
       '{_sanitize(json.dumps(payload.get("original_context", {})))}',
       '{_sanitize(json.dumps(payload.get("reviewed_context", {})))}',
       '{_sanitize(json.dumps(payload.get("generated_rules", [])))}',
       '{_sanitize(json.dumps(payload.get("selected_rules", [])))}',
       '{_sanitize(json.dumps(payload.get("rejected_rules", [])))}',
       '{_sanitize(json.dumps(payload.get("feedback", [])))}',
       {int(payload.get("readiness_score", 0) or 0)},
       '{now}',
       'app_user')
    """
    return bool(qry_exec(sql, token))


def latest_rule_design_history(table_fqn: str, token: str):
    return qry(
        f"""
        SELECT *
        FROM {RULE_DESIGN_HISTORY_TABLE}
        WHERE lower(table_fqn) = lower('{_sanitize(table_fqn)}')
        ORDER BY created_at DESC
        LIMIT 1
        """,
        token,
    )

def br_next_version_num(rule_id: str, token: str) -> int:
    df = qry(
        f"SELECT COALESCE(MAX(version_num), 0) AS max_version FROM {RULE_VERSIONS_TABLE} WHERE rule_id='{_sanitize(rule_id)}'",
        token,
    )
    if df.empty:
        return 1
    return int(df.iloc[0].get("max_version", 0) or 0) + 1


def br_versions(rule_id: str, token: str):
    return qry(
        f"""
        SELECT version_id, rule_id, version_num, status,
               sql_expression, pyspark_expression, parameters_json,
               rationale, created_at, created_by
        FROM {RULE_VERSIONS_TABLE}
        WHERE rule_id='{_sanitize(rule_id)}'
        ORDER BY version_num DESC
        """,
        token,
    )


def map_update_overrides(mapping_id: str, override_expression: str = "", override_severity: str = "", override_parameters_json: str = "", token: str = ""):
    now = datetime.utcnow().isoformat()
    sql = f"""
    UPDATE {RULE_MAPPING_TABLE}
    SET override_expression={'NULL' if not override_expression else f"'{_sanitize(override_expression)}'"},
        override_severity={'NULL' if not override_severity else f"'{_sanitize(override_severity)}'"},
        override_parameters={'NULL' if not override_parameters_json else f"'{_sanitize(override_parameters_json)}'"},
        updated_at='{now}',
        updated_by='app_user'
    WHERE mapping_id='{_sanitize(mapping_id)}'
      AND is_deleted=false
    """
    return qry_exec(sql, token)
