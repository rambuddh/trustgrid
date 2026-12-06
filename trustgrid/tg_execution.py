
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from trustgrid.tg_config import FAILED_RECORDS_TABLE, RULE_METRICS_TABLE, RUN_RESULTS_TABLE, RUNS_TABLE, TABLE_REGISTRY_TABLE
from trustgrid.tg_db import qry, qry_exec, json_sql, sql_int, sql_quote
from trustgrid.tg_rule_compiler import render_failure_sql
from trustgrid.tg_validation import validate_sql_logic
from trustgrid.tg_rules import br_list, map_list
from trustgrid.services.framework_registry_service import persist_rule_failure, persist_rule_run_result


def _sanitize(value: str) -> str:
    return (value or "").replace("'", "''")


def _quote_identifier(identifier: str) -> str:
    return f"`{identifier.replace('`', '')}`"

#default timezone
APP_DEFAULT_TZ = "Asia/Dubai"

def _now_iso(time_mode: str = "dubai") -> str:
    mode = str(time_mode or "dubai").strip().lower()
    if mode == "utc":
        return datetime.now(timezone.utc).isoformat()
    return datetime.now(ZoneInfo(APP_DEFAULT_TZ)).isoformat()


def _parse_json_object(value) -> dict:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        return json.loads(value)
    except Exception:
        return {}


def _resolve_mapping_predicate(row: dict) -> str:
    override_expression = str(row.get("override_expression") or "").strip()
    if override_expression:
        return override_expression
    rule_expression = str(row.get("rule_expression") or "").strip()
    if rule_expression:
        return rule_expression
    params = _parse_json_object(row.get("parameters"))
    return str(params.get("predicate_sql") or params.get("rule_expression") or "").strip()

def resolve_execution_expression(mapping_row: dict) -> str:
    override_expr = (mapping_row.get("override_expression") or "").strip()
    if override_expr:
        return override_expr
    return _resolve_mapping_predicate(mapping_row)

def resolve_run_scope(
    token: str,
    run_mode: str,
    selected_rule_ids=None,
    selected_mapping_ids=None,
    selected_table_fqns=None,
    warehouse_id: str = "",
):
    selected_rule_ids = selected_rule_ids or []
    selected_mapping_ids = selected_mapping_ids or []
    selected_table_fqns = selected_table_fqns or []

    maps = map_list(token, warehouse_id=warehouse_id)
    if maps.empty:
        return maps

    maps = maps[maps["effective_status"].astype(str) == "active"]

    if run_mode == "rule" and selected_rule_ids:
        maps = maps[maps["rule_id"].astype(str).isin([str(x) for x in selected_rule_ids])]

    elif run_mode == "mapping" and selected_mapping_ids:
        maps = maps[maps["mapping_id"].astype(str).isin([str(x) for x in selected_mapping_ids])]

    elif run_mode in {"table", "tables", "single_table"} and selected_table_fqns:
        maps = maps[maps["table_fqn"].astype(str).isin([str(x) for x in selected_table_fqns])]

    return maps

def resolve_scope_resolution(
    token: str,
    warehouse_id: str = "",
    run_mode: str = "mapping",
    selected_rule_ids=None,
    selected_mapping_ids=None,
    selected_table_fqns=None,
):
    scope_df = resolve_run_scope(
        token=token,
        run_mode=run_mode,
        selected_rule_ids=selected_rule_ids,
        selected_mapping_ids=selected_mapping_ids,
        selected_table_fqns=selected_table_fqns,
        warehouse_id=warehouse_id,
    )

    if scope_df is None or getattr(scope_df, "empty", True):
        return {
            "selected_table_fqns": selected_table_fqns or [],
            "selected_mapping_ids": [],
            "selected_rule_ids": [],
            "table_count": len(selected_table_fqns or []),
            "mapping_count": 0,
            "rule_count": 0,
        }

    mapping_ids = []
    rule_ids = []
    table_fqns = selected_table_fqns or []

    if "mapping_id" in scope_df.columns:
        mapping_ids = sorted(set(scope_df["mapping_id"].dropna().astype(str).tolist()))

    if "rule_id" in scope_df.columns:
        rule_ids = sorted(set(scope_df["rule_id"].dropna().astype(str).tolist()))

    if not table_fqns and "table_fqn" in scope_df.columns:
        table_fqns = sorted(set(scope_df["table_fqn"].dropna().astype(str).tolist()))

    return {
        "selected_table_fqns": table_fqns,
        "selected_mapping_ids": mapping_ids,
        "selected_rule_ids": rule_ids,
        "table_count": len(table_fqns),
        "mapping_count": len(mapping_ids),
        "rule_count": len(rule_ids),
    }

def _table_registry_map(token: str):
    df = qry(f"SELECT * FROM {TABLE_REGISTRY_TABLE}", token, context="table_registry_map")
    if df.empty:
        return {}
    out = {}
    for _, row in df.iterrows():
        out[str(row.get("table_fqn") or "")] = row.to_dict()
    return out


def _scope_filter_sql(table_fqn: str, table_meta: dict) -> str:
    table_type = str(table_meta.get("table_type") or "full_refresh")
    partition_column = str(table_meta.get("partition_column") or "").strip()
    if table_type == "incremental" and partition_column:
        col = _quote_identifier(partition_column)
        return f"{col} = (SELECT MAX({col}) FROM {table_fqn})"
    return ""

def _is_safe_predicate(expr: str) -> bool:
    e = f" {str(expr or '').strip().lower()} "
    if not e.strip():
        return False

    blocked = [
        ";", "--", "/*", "*/",
        " drop ", " delete ", " insert ", " update ", " merge ",
        " alter ", " create ", " grant ", " revoke ", " truncate ",
    ]
    return not any(tok in e for tok in blocked)

def _is_cross_table_rule(row: dict) -> bool:
    """Return True if this mapping row should be executed as a cross-table rule."""
    rule_type = str(row.get("category") or row.get("rule_type") or "").strip().lower()
    if rule_type == "cross_table":
        return True
    # Also treat it as cross-table if the expression is a full SELECT that spans multiple tables
    expr = str(row.get("rule_expression") or row.get("override_expression") or "").strip()
    if expr and expr.upper().startswith("SELECT"):
        from trustgrid.services.cross_table_rule_service import extract_involved_tables
        if len(extract_involved_tables(expr)) >= 2:
            return True
    return False


def _build_failure_sql(row: dict, table_meta: dict | None = None) -> str:
    # Cross-table rules bypass the single-table render path entirely
    if _is_cross_table_rule(row):
        expr = str(row.get("override_expression") or row.get("rule_expression") or "").strip()
        if not expr:
            params = _parse_json_object(row.get("parameters"))
            expr = str(params.get("predicate_sql") or params.get("full_sql") or "").strip()
        return expr  # returned as-is; _build_failure_count_sql wraps it

    table_fqn = str(row["table_fqn"])
    params = _parse_json_object(row.get('parameters'))
    if row.get('override_parameters'):
        params.update(_parse_json_object(row.get('override_parameters')))
    if row.get('column_name') and not params.get('target_column'):
        params['target_column'] = row.get('column_name')
    pk_cols = params.get('pk_columns') or params.get('primary_key_columns') or (table_meta or {}).get('primary_key_columns') or []
    if isinstance(pk_cols, str):
        pk_cols = [x.strip() for x in pk_cols.split(',') if x.strip()]
    expr = str(row.get('override_expression') or '').strip() or str(params.get('logic_sql') or params.get('predicate_sql') or row.get('rule_expression') or '').strip()
    sql = render_failure_sql(
        str(row.get("category") or row.get("rule_type") or ""),
        table_fqn=table_fqn,
        column_name=str(row.get('column_name') or ''),
        params=params,
        pk_columns=pk_cols,
        custom_sql=expr,
    )
    scope_filter = _scope_filter_sql(table_fqn, table_meta or {})
    if scope_filter and sql:
        return f"SELECT * FROM ({sql}) failures WHERE ({scope_filter}) OR TRUE"
    return sql


def _build_failure_count_sql(detail_sql: str) -> str:
    base = str(detail_sql or '').strip().rstrip(';')
    if not base:
        return 'SELECT 0 AS failure_count'
    return f"SELECT COUNT(*) AS failure_count FROM ({base}) failure_rows"


def mark_stale_queued_runs(token: str, warehouse_id: str, older_than_hours: int = 6):
    sql = f"""
    UPDATE {RUNS_TABLE}
    SET status = 'stale_queue',
        change_status = 'expired'
    WHERE status IN ('queued', 'pending_execute')
      AND requested_at < current_timestamp() - INTERVAL {int(older_than_hours)} HOURS
    """
    return qry_exec(sql, token, warehouse_id, context="mark_stale_queued_runs")

def _normalize_scope_values(values) -> list[str]:
    return sorted(str(x).strip() for x in (values or []) if str(x).strip())


def build_scope_key(
    run_mode: str,
    selected_rule_ids=None,
    selected_mapping_ids=None,
    selected_table_fqns=None,
    compute_mode: str = "sql_warehouse",
) -> str:
    table_key = ",".join(_normalize_scope_values(selected_table_fqns))
    mapping_key = ",".join(_normalize_scope_values(selected_mapping_ids))
    rule_key = ",".join(_normalize_scope_values(selected_rule_ids))

    return "||".join([
        str(run_mode or "table").strip(),
        table_key,
        mapping_key,
        rule_key,
        str(compute_mode or "sql_warehouse").strip(),
    ])


def find_existing_scope_run(
    token: str,
    warehouse_id: str,
    scope_key: str,
):
    if not str(scope_key or "").strip():
        return None

    df = qry(
        f"""
        SELECT run_id, status, requested_at, change_status
        FROM {RUNS_TABLE}
        WHERE scope_key = '{_sanitize(scope_key)}'
          AND status IN ('pending_execute', 'queued', 'running', 'in_progress')
        ORDER BY requested_at ASC
        """,
        token,
        warehouse_id,
        context="find_existing_scope_run",
    )

    if df.empty:
        return None
    return df.iloc[0].to_dict()


def get_run_record(token: str, warehouse_id: str, run_id: str):
    if not str(run_id or "").strip():
        return None
    df = qry(
        f"""
        SELECT run_id, run_mode, scope_json, requested_at, status, compute_mode, change_status, scope_key, details_json, external_run_id, status_message
        FROM {RUNS_TABLE}
        WHERE run_id = '{_sanitize(run_id)}'
        LIMIT 1
        """,
        token,
        warehouse_id,
        context="get_run_record",
    )
    if df.empty:
        return None
    return df.iloc[0].to_dict()


def get_next_queued_run(token: str, warehouse_id: str, scope_key: str):
    if not str(scope_key or "").strip():
        return None
    df = qry(
        f"""
        SELECT run_id, run_mode, scope_json, requested_at, status, compute_mode, change_status, scope_key, details_json
        FROM {RUNS_TABLE}
        WHERE scope_key = '{_sanitize(scope_key)}'
          AND status = 'queued'
        ORDER BY requested_at ASC
        LIMIT 1
        """,
        token,
        warehouse_id,
        context="get_next_queued_run",
    )
    if df.empty:
        return None
    return df.iloc[0].to_dict()

def get_scope_queue(token: str, warehouse_id: str, scope_key: str):
    if not str(scope_key or "").strip():
        return pd.DataFrame()

    return qry(
        f"""
        SELECT run_id, status, change_status, requested_at, scope_key, compute_mode, details_json, external_run_id
        FROM {RUNS_TABLE}
        WHERE scope_key = '{_sanitize(scope_key)}'
        ORDER BY requested_at ASC
        """,
        token,
        warehouse_id,
        context="get_scope_queue",
    )


def has_scope_blocker(token: str, warehouse_id: str, scope_key: str) -> bool:
    df = get_scope_queue(token, warehouse_id, scope_key)
    if df.empty:
        return False

    blockers = df[
        (
            df["status"].astype(str).str.lower().isin(
                ["pending_execute", "running", "in_progress"]
            )
        )
        |
        (
            (df["status"].astype(str).str.lower() == "queued")
            &
            (df["change_status"].astype(str).str.lower().isin(["submitted", "released", "ready_to_submit"]))
        )
    ]
    return not blockers.empty


def get_scope_keys_for_run_ids(token: str, warehouse_id: str, run_ids: list[str]) -> list[str]:
    clean_ids = [str(x).strip() for x in (run_ids or []) if str(x).strip()]
    if not clean_ids:
        return []

    safe_ids = ", ".join(f"'{_sanitize(x)}'" for x in clean_ids)
    df = qry(
        f"""
        SELECT DISTINCT scope_key
        FROM {RUNS_TABLE}
        WHERE run_id IN ({safe_ids})
          AND COALESCE(scope_key, '') <> ''
        """,
        token,
        warehouse_id,
        context="get_scope_keys_for_run_ids",
    )
    if df.empty:
        return []
    return [str(x).strip() for x in df["scope_key"].dropna().astype(str).tolist() if str(x).strip()]

def execute_manual_run(
    token: str,
    warehouse_id: str,
    run_mode: str,
    selected_rule_ids: list[str] | None = None,
    selected_mapping_ids: list[str] | None = None,
    selected_table_fqns: list[str] | None = None,
    compute_mode: str = "sql_warehouse",
    job_id: str = "",
    notebook_path: str = "",
    create_job_if_missing: str = "no",
    job_params: str = "",
    cluster_id: str = "",
):
    scope_df = resolve_run_scope(
        token,
        run_mode,
        selected_rule_ids,
        selected_mapping_ids,
        selected_table_fqns,
        warehouse_id=warehouse_id,
    )

    scope_key = build_scope_key(
        run_mode=run_mode,
        selected_rule_ids=selected_rule_ids,
        selected_mapping_ids=selected_mapping_ids,
        selected_table_fqns=selected_table_fqns,
        compute_mode=compute_mode,
    )
    run_id = str(uuid.uuid4())
    requested_at = _now_iso()

    if compute_mode in {"notebook_job", "workflow_job", "dedicated_compute", "pyspark_cluster"}:
        existing_scope_run = find_existing_scope_run(token, warehouse_id, scope_key)

        initial_status = "queued" if existing_scope_run else "pending_execute"
        initial_change_status = "duplicate_waiting" if existing_scope_run else "ready_to_submit"

        queued_details = [{
            "mapping_id": None,
            "rule_id": None,
            "rule_name": "__queued_request__",
            "table_fqn": ",".join(selected_table_fqns or []),
            "column_name": None,
            "status": initial_status,
            "failure_count": 0,
            "query": "",
            "table_type": "queued",
            "compute_mode": compute_mode,
            "job_id": job_id or "",
            "notebook_path": notebook_path or "",
            "create_job_if_missing": create_job_if_missing or "no",
            "job_params": job_params or "",
            "cluster_id": cluster_id or "",
            "requested_rule_ids": ",".join(str(x) for x in (selected_rule_ids or [])),
            "requested_mapping_ids": ",".join(str(x) for x in (selected_mapping_ids or [])),
            "requested_table_fqns": ",".join(str(x) for x in (selected_table_fqns or [])),
            "scope_key": scope_key,
        }]

        _save_run(
            run_id,
            run_mode,
            requested_at,
            initial_status,
            queued_details,
            token,
            warehouse_id,
            compute_mode=compute_mode,
            change_status=initial_change_status,
            total_checks_override=len(scope_df) if not getattr(scope_df, "empty", True) else 0,
            scope_key=scope_key,
        )

        if existing_scope_run:
            return {
                "run_id": run_id,
                "status": "queued",
                "change_status": "duplicate_waiting",
                "scope_key": scope_key,
                "total_checks": len(scope_df) if not getattr(scope_df, "empty", True) else 0,
                "passed_checks": 0,
                "failed_checks": 0,
                "details": queued_details,
                "message": (
                    f"A matching {compute_mode} run is already active or pending. "
                    f"This duplicate request has been queued and will be eligible to start after the current run finishes."
                ),
            }

        return {
            "run_id": run_id,
            "status": "pending_execute",
            "change_status": "ready_to_submit",
            "scope_key": scope_key,
            "total_checks": len(scope_df) if not getattr(scope_df, "empty", True) else 0,
            "passed_checks": 0,
            "failed_checks": 0,
            "details": queued_details,
            "message": f"Run request captured for {compute_mode}. It is ready for submission.",
        }
    if scope_df.empty:
        _save_run(
            run_id,
            run_mode,
            requested_at,
            "completed",
            [],
            token,
            warehouse_id,
            compute_mode=compute_mode,
            scope_key=scope_key,
        )
        return {
            "run_id": run_id,
            "status": "completed",
            "total_checks": 0,
            "passed_checks": 0,
            "failed_checks": 0,
            "details": [],
        }

    registry = _table_registry_map(token)
    details = []
    passed = 0
    failed = 0

    for _, row in scope_df.iterrows():
        table_fqn = str(row.get("table_fqn") or "")
        table_meta = registry.get(table_fqn, {})
        query = _build_failure_sql(row.to_dict(), table_meta)
        sql_errors = validate_sql_logic(query)
        if sql_errors:
            failure_count = 0
            status = 'failed'
            details.append({
                'mapping_id': row.get('mapping_id'),
                'rule_id': row.get('rule_id'),
                'rule_name': row.get('rule_name'),
                'table_fqn': table_fqn,
                'column_name': row.get('column_name'),
                'status': 'failed',
                'failure_count': 0,
                'query': query,
                'table_type': table_meta.get('table_type', 'full_refresh'),
                'compute_mode': compute_mode,
                'severity': row.get('severity', 'warning'),
                'validation_error': '; '.join(sql_errors),
            })
            failed += 1
            continue
        count_df = qry(_build_failure_count_sql(query), token, warehouse_id, context=f"rule_check:{row.get('rule_id')}")
        failure_count = int(count_df.iloc[0].get("failure_count", 0)) if not count_df.empty else 0
        status = "passed" if failure_count == 0 else "failed"

        if status == "passed":
            passed += 1
        else:
            failed += 1

        # Check if this failure is a known/acknowledged issue
        known_issue = False
        if status == "failed":
            try:
                from trustgrid.services.known_issue_service import is_acknowledged
                known_issue = is_acknowledged(
                    table_fqn, token, warehouse_id,
                    rule_id=str(row.get("rule_id") or ""),
                    mapping_id=str(row.get("mapping_id") or ""),
                )
            except Exception:
                pass

        details.append({
            "mapping_id": row.get("mapping_id"),
            "rule_id": row.get("rule_id"),
            "rule_name": row.get("rule_name"),
            "table_fqn": table_fqn,
            "column_name": row.get("column_name"),
            "status": status,
            "failure_count": failure_count,
            "query": query,
            "table_type": table_meta.get("table_type", "full_refresh"),
            "compute_mode": compute_mode,
            "severity": row.get("severity", "warning"),
            "known_issue": known_issue,
        })

    summary_status = "completed" if failed == 0 else "partial_success"

    _save_run(
        run_id,
        run_mode,
        requested_at,
        summary_status,
        details,
        token,
        warehouse_id,
        compute_mode=compute_mode,
        scope_key=scope_key,
    )
    _save_run_results(run_id, requested_at, details, token, warehouse_id)
    _save_metric_events(run_id, requested_at, details, token, warehouse_id)

    result = {
        "run_id": run_id,
        "status": summary_status,
        "total_checks": len(details),
        "passed_checks": passed,
        "failed_checks": failed,
        "details": details,
        "message": "Execution completed via SQL warehouse.",
    }

    # Fire Slack alert if failures and policy has notify_on_failure + webhook
    if failed > 0:
        try:
            from trustgrid.services.policy_service import notify_run_completion
            table_fqns = list({d.get("table_fqn", "") for d in details if d.get("table_fqn")})
            for tbl in table_fqns[:3]:  # cap at 3 tables per run
                notify_run_completion(
                    {**result, "table_fqn": tbl, "trigger_source": "sql_warehouse"},
                    token, warehouse_id,
                )
        except Exception:
            pass  # Slack alert is best-effort — never block run result

    # Create JIRA tickets for NEW (non-acknowledged) failures if integration is configured
    try:
        from trustgrid.services.jira_confluence_service import create_tickets_for_run
        create_tickets_for_run(result, token, warehouse_id)
    except Exception:
        pass  # JIRA integration is best-effort

    # Autonomous incident grouping / AI learning updates are also best-effort.
    try:
        from trustgrid.services.incident_service import sync_incidents_from_run
        sync_incidents_from_run(result, token, warehouse_id)
    except Exception:
        pass
    try:
        from trustgrid.services.learning_service import refresh_learning_state
        refresh_learning_state(token, warehouse_id, max_instances=20)
    except Exception:
        pass

    return result

def _save_run(
    run_id: str,
    run_mode: str,
    requested_at: str,
    status: str,
    details: list[dict],
    token: str,
    warehouse_id: str,
    compute_mode: str = "sql_warehouse",
    change_status: str = "active",
    total_checks_override: int | None = None,
    scope_key: str = "",
):
    details_json = json.dumps(details)
    total_checks = total_checks_override if total_checks_override is not None else len(details)
    passed = sum(1 for d in details if d.get("status") == "passed")
    failed = sum(1 for d in details if d.get("status") == "failed")

    scope_payload = {
        "run_id": run_id,
        "run_mode": run_mode,
        "compute_mode": compute_mode,
        "change_status": change_status,
        "details": details[:20],
    }

    scope_key = _sanitize(scope_key or "")

    sql = f"""
    INSERT INTO {RUNS_TABLE}
      (run_id, run_mode, scope_json, requested_at, requested_by, status, total_checks, passed_checks, failed_checks, details_json, compute_mode, change_status, scope_key, created_at, updated_at)
    VALUES
      ('{_sanitize(run_id)}', '{_sanitize(run_mode)}', '{_sanitize(json.dumps(scope_payload))}',
       '{requested_at}', 'app_user', '{_sanitize(status)}', {total_checks}, {passed}, {failed},
       '{_sanitize(details_json)}', '{_sanitize(compute_mode)}', '{_sanitize(change_status)}', '{scope_key}', '{requested_at}', '{requested_at}')
    """
    qry_exec(sql, token, warehouse_id, context="save_run", raise_on_error=True)


def update_run_status(
    run_id: str,
    status: str,
    token: str,
    warehouse_id: str,
    change_status: str = "active",
    raise_on_error: bool = False,
):
    now = _now_iso()
    sql = f"""
    UPDATE {RUNS_TABLE}
    SET status = '{_sanitize(status)}',
        change_status = '{_sanitize(change_status)}',
        updated_at = '{now}'
    WHERE run_id = '{_sanitize(run_id)}'
    """
    return qry_exec(sql, token, warehouse_id, context="update_run_status", raise_on_error=raise_on_error)

def release_next_queued_run(token: str, warehouse_id: str, scope_key: str):
    if not str(scope_key or "").strip():
        return None

    if has_scope_blocker(token, warehouse_id, scope_key):
        return None

    next_run = get_next_queued_run(token, warehouse_id, scope_key)
    if not next_run:
        return None

    next_run_id = str(next_run.get("run_id") or "").strip()
    if not next_run_id:
        return None

    update_run_status(
        run_id=next_run_id,
        status="pending_execute",
        change_status="released",
        token=token,
        warehouse_id=warehouse_id,
    )
    return get_run_record(token, warehouse_id, next_run_id)

def _stringify_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=str)
    return str(value)


def _build_failed_rows_sql(item: dict, limit: int = 100) -> str:
    base_query = str(item.get("query") or "").strip().rstrip(";")
    if not base_query:
        return ""
    return f"SELECT * FROM ({base_query}) failed_rows LIMIT {int(limit)}"


def _save_failed_record_samples(run_id: str, result_id: str, item: dict, token: str, warehouse_id: str, requested_at: str, sample_limit: int = 100):
    if str(item.get("status") or "") != "failed":
        return 0
    sample_query = _build_failed_rows_sql(item, limit=sample_limit)
    if not sample_query:
        return 0
    try:
        sample_df = qry(sample_query, token, warehouse_id, context="failed_record_samples")
    except Exception:
        return 0
    if sample_df is None or sample_df.empty:
        return 0

    inserted = 0
    for _, row in sample_df.iterrows():
        payload = {col: _stringify_cell(row[col]) for col in sample_df.columns}
        business_key = " | ".join(f"{col}={payload[col]}" for col in list(sample_df.columns)[:3])
        sql = f"""
        INSERT INTO {FAILED_RECORDS_TABLE}
          (failure_id, run_id, result_id, rule_id, mapping_id, table_fqn, column_name, failed_at, business_key, failed_row_json, failure_reason, query_text, severity, created_at, updated_at)
        VALUES
          ('{_sanitize(str(uuid.uuid4()))}', '{_sanitize(run_id)}', '{_sanitize(result_id)}', '{_sanitize(str(item.get("rule_id") or ""))}',
           '{_sanitize(str(item.get("mapping_id") or ""))}', '{_sanitize(str(item.get("table_fqn") or ""))}', '{_sanitize(str(item.get("column_name") or ""))}',
           '{requested_at}', '{_sanitize(business_key)}', '{_sanitize(json.dumps(payload))}', '{_sanitize(str(item.get("validation_error") or item.get("rule_name") or "Rule failure"))}',
           '{_sanitize(str(item.get("query") or ""))}', '{_sanitize(str(item.get("severity") or "warning"))}', '{requested_at}', '{requested_at}')
        """
        qry_exec(sql, token, warehouse_id, context="save_failed_record_sample", raise_on_error=False)
        try:
            persist_rule_failure(
                run_id=run_id,
                rule_run_id=str(item.get("_phase1_rule_run_id") or ""),
                instance_id=str(item.get("_phase1_instance_id") or ""),
                item=item,
                payload=payload,
                business_key=business_key,
                requested_at=requested_at,
                token=token,
                warehouse_id=warehouse_id,
            )
        except Exception:
            pass
        inserted += 1
    return inserted


def _save_run_results(run_id: str, requested_at: str, details: list[dict], token: str, warehouse_id: str):
    for item in details:
        result_id = str(uuid.uuid4())
        sql = f"""
        INSERT INTO {RUN_RESULTS_TABLE}
          (result_id, run_id, rule_id, mapping_id, table_fqn, column_name, rule_name, status, failure_count, query_text, metric_date, compute_mode, created_at, updated_at)
        VALUES
          ('{_sanitize(result_id)}', '{_sanitize(run_id)}', '{_sanitize(str(item.get("rule_id") or ""))}',
           '{_sanitize(str(item.get("mapping_id") or ""))}', '{_sanitize(str(item.get("table_fqn") or ""))}',
           '{_sanitize(str(item.get("column_name") or ""))}', '{_sanitize(str(item.get("rule_name") or ""))}',
           '{_sanitize(str(item.get("status") or ""))}', {int(item.get("failure_count", 0) or 0)},
           '{_sanitize(str(item.get("query") or ""))}', '{requested_at[:10]}', '{_sanitize(str(item.get("compute_mode") or "sql_warehouse"))}',
           '{requested_at}', '{requested_at}')
        """
        qry_exec(sql, token, warehouse_id, context="save_run_results", raise_on_error=True)
        try:
            rule_run_id, instance_id = persist_rule_run_result(
                run_id,
                result_id,
                item,
                requested_at=requested_at,
                token=token,
                warehouse_id=warehouse_id,
            )
            item["_phase1_rule_run_id"] = rule_run_id
            item["_phase1_instance_id"] = instance_id
        except Exception:
            item["_phase1_rule_run_id"] = ""
            item["_phase1_instance_id"] = ""
        if str(item.get("status") or "") == "failed":
            _save_failed_record_samples(run_id, result_id, item, token, warehouse_id, requested_at)


def _save_metric_events(run_id: str, requested_at: str, details: list[dict], token: str, warehouse_id: str):
    metric_date = requested_at[:10]
    for item in details:
        checked = 1
        failed = int(1 if item.get("status") == "failed" else 0)
        pass_rate = 0.0 if failed else 1.0
        sql = f"""
        INSERT INTO {RULE_METRICS_TABLE}
          (metric_id, metric_date, run_id, rule_id, mapping_id, rule_name, table_fqn, column_name, checked_count, failed_count, pass_rate, status, compute_mode, created_at, updated_at)
        VALUES
          ('{_sanitize(str(uuid.uuid4()))}', '{metric_date}', '{_sanitize(run_id)}', '{_sanitize(str(item.get("rule_id") or ""))}',
           '{_sanitize(str(item.get("mapping_id") or ""))}', '{_sanitize(str(item.get("rule_name") or ""))}',
           '{_sanitize(str(item.get("table_fqn") or ""))}', '{_sanitize(str(item.get("column_name") or ""))}',
           {checked}, {failed}, {pass_rate}, '{_sanitize(str(item.get("status") or ""))}',
           '{_sanitize(str(item.get("compute_mode") or "sql_warehouse"))}', '{requested_at}', '{requested_at}')
        """
        qry_exec(sql, token, warehouse_id, context="save_metric_events", raise_on_error=True)

def build_workflow_params(
    run_mode: str,
    selected_table_fqns=None,
    selected_mapping_ids=None,
    selected_rule_ids=None,
    warehouse_id: str = "",
    cluster_id: str = "",
):
    return {
        "run_mode": run_mode or "single_table",
        "table_fqns": ",".join(selected_table_fqns or []),
        "mapping_ids": ",".join(selected_mapping_ids or []),
        "rule_ids": ",".join(selected_rule_ids or []),
        "warehouse_id": warehouse_id or "",
        "cluster_id": cluster_id or "",
    }

# trustgrid/tg_execution.py
def run_history(token: str, warehouse_id: str = ""):
    return qry(
        f"""
        SELECT run_id,
               run_mode,
               requested_at,
               status,
               total_checks,
               passed_checks,
               failed_checks,
               compute_mode,
               change_status,
               external_run_id,
               status_message,
               scope_key
        FROM {RUNS_TABLE}
        ORDER BY requested_at DESC
        """,
        token,
        warehouse_id,
        context="run_history",
    )
    
def delete_runs(token: str, warehouse_id: str, run_ids: list[str]):
    clean_ids = [str(x).strip() for x in (run_ids or []) if str(x).strip()]
    if not clean_ids:
        return 0, "No run IDs provided."

    safe_ids = ", ".join(f"'{_sanitize(x)}'" for x in clean_ids)

    active_df = qry(
        f"""
        SELECT run_id, status
        FROM {RUNS_TABLE}
        WHERE run_id IN ({safe_ids})
        """,
        token,
        warehouse_id,
        context="delete_runs_active_check",
    )

    active_statuses = {"running", "in_progress"}

    protected = active_df[
        active_df["status"].astype(str).str.lower().isin(active_statuses)
    ] if not active_df.empty else pd.DataFrame()

    if not protected.empty:
        blocked = ", ".join(protected["run_id"].astype(str).tolist())
        return 0, f"Cannot delete active runs: {blocked}"

    ok_results = qry_exec(
        f"DELETE FROM {RUN_RESULTS_TABLE} WHERE run_id IN ({safe_ids})",
        token,
        warehouse_id,
        context="delete_run_results",
    )
    ok_metrics = qry_exec(
        f"DELETE FROM {RULE_METRICS_TABLE} WHERE run_id IN ({safe_ids})",
        token,
        warehouse_id,
        context="delete_metric_events",
    )
    ok_runs = qry_exec(
        f"DELETE FROM {RUNS_TABLE} WHERE run_id IN ({safe_ids})",
        token,
        warehouse_id,
        context="delete_run_history",
    )

    if ok_results and ok_metrics and ok_runs:
        return len(clean_ids), f"Deleted {len(clean_ids)} run(s)."

    return 0, "Delete failed. Some run records may still exist."

def run_scope_options(token: str, warehouse_id: str = ""):
    rules = br_list(token, warehouse_id=warehouse_id)
    mappings = map_list(token, warehouse_id=warehouse_id)
    rule_options = [] if rules.empty else [{"label": f"{row.get('rule_name')} ({row.get('category') or row.get('rule_type')})", "value": row.get("rule_id")} for _, row in rules.iterrows()]
    mapping_options = [] if mappings.empty else [{"label": f"{row.get('table_fqn')}.{row.get('column_name')} → {row.get('rule_name')}", "value": row.get("mapping_id")} for _, row in mappings.iterrows()]
    table_options = [] if mappings.empty else [{"label": fqn, "value": fqn} for fqn in sorted(mappings["table_fqn"].astype(str).unique())]
    return rule_options, mapping_options, table_options


def trend_frames(
    token: str,
    warehouse_id: str = "",
    date_from: str = "",
    date_to: str = "",
    table_fqns: list[str] | None = None,
    rule_names: list[str] | None = None,
):
    where = []

    if date_from:
        where.append(f"metric_date >= '{_sanitize(date_from)}'")
    if date_to:
        where.append(f"metric_date <= '{_sanitize(date_to)}'")

    if table_fqns:
        safe_tables = [f"'{_sanitize(str(x))}'" for x in table_fqns if str(x).strip()]
        if safe_tables:
            where.append(f"table_fqn IN ({', '.join(safe_tables)})")

    if rule_names:
        safe_rules = [f"'{_sanitize(str(x))}'" for x in rule_names if str(x).strip()]
        if safe_rules:
            where.append(f"rule_name IN ({', '.join(safe_rules)})")

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    metrics = qry(
        f"""
        SELECT metric_date, run_id, rule_id, mapping_id, rule_name, table_fqn, column_name,
               checked_count, failed_count, pass_rate, status, compute_mode
        FROM {RULE_METRICS_TABLE}
        {where_sql}
        ORDER BY metric_date ASC
        """,
        token,
        warehouse_id,
    )

    runs = qry(
        f"""
        SELECT run_id, run_mode, requested_at, status, total_checks, passed_checks, failed_checks, compute_mode, change_status
        FROM {RUNS_TABLE}
        ORDER BY requested_at DESC
        """,
        token,
        warehouse_id,
    )

    results = qry(
        f"""
        SELECT result_id, run_id, rule_name, table_fqn, column_name, status, failure_count, metric_date, compute_mode
        FROM {RUN_RESULTS_TABLE}
        {where_sql}
        ORDER BY metric_date DESC
        """,
        token,
        warehouse_id,
    )

    return metrics, runs, results
