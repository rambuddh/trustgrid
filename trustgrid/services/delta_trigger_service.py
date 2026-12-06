"""
trustgrid/services/delta_trigger_service.py
Delta-aware trigger service.
Checks monitored tables for new Delta versions and triggers QA runs
when data has changed. Designed to be called from a scheduled notebook/job.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime
from typing import Any

import pandas as pd

_log = logging.getLogger("trustgrid")

from trustgrid.tg_config import MONITOR_TABLE, TRIGGER_EVENTS_TABLE
from trustgrid.tg_db import qry, qry_exec, trigger_workflow
from trustgrid.tg_execution import execute_manual_run


def _sanitize(value: str) -> str:
    return (value or "").replace("'", "''")


def get_latest_history_event(table_fqn: str, token: str, warehouse_id: str = "") -> dict[str, Any]:
    """Get the latest Delta history record for a table via DESCRIBE HISTORY."""
    try:
        df = qry(f"DESCRIBE HISTORY {table_fqn} LIMIT 1", token, warehouse_id)
        if df is not None and not df.empty:
            row = df.iloc[0].to_dict()
            return {
                "version": int(row.get("version")) if row.get("version") is not None else None,
                "timestamp": str(row.get("timestamp") or ""),
                "operation": str(row.get("operation") or "UNKNOWN").upper(),
                "operation_parameters": row.get("operationParameters"),
                "user_name": str(row.get("userName") or ""),
            }
    except Exception:
        pass
    return {}


def get_monitored_tables(token: str, warehouse_id: str = "") -> pd.DataFrame:
    """Get all monitored tables with their trigger config."""
    return qry(
        f"""
        SELECT coalesce(table_name, table_fqn) AS table_name,
               table_fqn,
               trigger_mode,
               activation_mode,
               active_rule_count,
               last_seen_version,
               last_processed_version,
               run_strategy,
               last_operation,
               last_event_ts
        FROM {MONITOR_TABLE}
        WHERE coalesce(is_monitored, true) = true
        ORDER BY coalesce(table_name, table_fqn)
        """,
        token,
        warehouse_id,
    )


def _save_trigger_event(
    token: str,
    warehouse_id: str,
    *,
    table_fqn: str,
    detected_version: int,
    previous_processed_version: int,
    operation_type: str,
    trigger_status: str,
    run_id: str = "",
    error_message: str = "",
) -> None:
    now = datetime.utcnow().isoformat()
    qry_exec(
        f"""
        INSERT INTO {TRIGGER_EVENTS_TABLE}
          (trigger_event_id, table_fqn, detected_version, previous_processed_version, operation_type,
           trigger_mode, trigger_status, run_id, error_message, created_at)
        VALUES
          ('{str(uuid.uuid4())}', '{_sanitize(table_fqn)}', {int(detected_version)}, {int(previous_processed_version)},
           '{_sanitize(operation_type)}', 'delta_version', '{_sanitize(trigger_status)}', '{_sanitize(run_id)}',
           '{_sanitize(error_message)}', '{now}')
        """,
        token,
        warehouse_id,
        context="save_trigger_event",
        raise_on_error=False,
    )


def check_and_trigger_delta_runs(
    token: str,
    warehouse_id: str = "",
    execution_mode: str = "sql_warehouse",
    job_id: str = "",
) -> list[dict]:
    """
    Checks all delta_version-triggered tables for new versions and triggers QA runs where needed.

    Returns a list of action results:
    [{table_fqn, action, current_version, last_processed_version, operation, run_id, message}]
    """
    try:
        monitored = get_monitored_tables(token, warehouse_id)
    except Exception as exc:
        _log.warning("[delta_trigger] get_monitored_tables failed: %s", exc)
        return []
    if monitored is None or monitored.empty:
        return [{"action": "skip", "message": "No monitored tables found"}]

    delta_tables = monitored[monitored["trigger_mode"].astype(str) == "delta_version"]
    if delta_tables.empty:
        return [{"action": "skip", "message": "No delta_version-triggered tables found"}]

    results = []
    for _, row in delta_tables.iterrows():
        table_fqn = str(row.get("table_name") or row.get("table_fqn") or "").strip()
        if not table_fqn:
            continue

        last_processed = row.get("last_processed_version")
        try:
            last_processed = int(last_processed) if last_processed is not None else -1
        except (ValueError, TypeError):
            last_processed = -1

        latest_event = get_latest_history_event(table_fqn, token, warehouse_id)
        current_version = latest_event.get("version")
        latest_operation = str(latest_event.get("operation") or "UNKNOWN")
        latest_event_ts = str(latest_event.get("timestamp") or "")
        if current_version is None:
            results.append({
                "table_fqn": table_fqn,
                "action": "error",
                "message": "Could not read Delta version",
            })
            continue

        now = datetime.utcnow().isoformat()
        qry_exec(
            f"UPDATE {MONITOR_TABLE} "
            f"SET last_seen_version = {current_version}, last_operation = '{_sanitize(latest_operation)}', "
            f"last_event_ts = current_timestamp(), updated_at = '{now}' "
            f"WHERE coalesce(table_name, table_fqn) = '{_sanitize(table_fqn)}'",
            token,
            warehouse_id,
            context="update_monitor_seen_version",
            raise_on_error=False,
        )

        if current_version <= last_processed:
            results.append({
                "table_fqn": table_fqn,
                "action": "no_change",
                "current_version": current_version,
                "last_processed_version": last_processed,
                "operation": latest_operation,
                "message": f"No new data (version {current_version} already processed)",
            })
            continue

        try:
            if execution_mode in ("notebook_job", "workflow_job") and job_id:
                from trustgrid.tg_config import TG_CATALOG, get_databricks_host
                params = {
                    "run_mode": "table",
                    "table_fqns": table_fqn,
                    "warehouse_id": warehouse_id,
                    "trigger": "delta_version",
                    "delta_version": str(current_version),
                    "delta_operation": latest_operation,
                    "delta_event_ts": latest_event_ts,
                    "catalog": TG_CATALOG,
                    "databricks_host": get_databricks_host(),
                    "databricks_token": token,
                }
                trigger_resp = trigger_workflow(job_id, token, params)
                run_id = str(trigger_resp.get("run_id") or "workflow_triggered")
                message = f"Workflow job {job_id} triggered for version {current_version} ({latest_operation})"
            else:
                result = execute_manual_run(
                    token=token,
                    warehouse_id=warehouse_id,
                    run_mode="table",
                    selected_table_fqns=[table_fqn],
                    compute_mode="sql_warehouse",
                    job_params=json.dumps({
                        "trigger": "delta_version",
                        "delta_version": current_version,
                        "delta_operation": latest_operation,
                        "delta_event_ts": latest_event_ts,
                    }),
                )
                run_id = str(result.get("run_id") or "")
                message = f"SQL warehouse run completed for version {current_version} ({latest_operation})"

            qry_exec(
                f"UPDATE {MONITOR_TABLE} "
                f"SET last_processed_version = {current_version}, last_operation = '{_sanitize(latest_operation)}', "
                f"last_event_ts = current_timestamp(), updated_at = '{now}' "
                f"WHERE coalesce(table_name, table_fqn) = '{_sanitize(table_fqn)}'",
                token,
                warehouse_id,
                context="update_monitor_processed_version",
                raise_on_error=False,
            )
            _save_trigger_event(
                token,
                warehouse_id,
                table_fqn=table_fqn,
                detected_version=current_version,
                previous_processed_version=last_processed,
                operation_type=latest_operation,
                trigger_status="triggered",
                run_id=run_id,
            )
            results.append({
                "table_fqn": table_fqn,
                "action": "triggered",
                "current_version": current_version,
                "last_processed_version": last_processed,
                "operation": latest_operation,
                "run_id": run_id,
                "message": message,
            })
        except Exception as exc:
            _save_trigger_event(
                token,
                warehouse_id,
                table_fqn=table_fqn,
                detected_version=current_version,
                previous_processed_version=last_processed,
                operation_type=latest_operation,
                trigger_status="error",
                error_message=str(exc),
            )
            results.append({
                "table_fqn": table_fqn,
                "action": "error",
                "current_version": current_version,
                "operation": latest_operation,
                "message": f"Trigger failed: {exc}",
            })

    return results


def update_trigger_mode(
    table_fqn: str,
    trigger_mode: str,
    token: str,
    warehouse_id: str = "",
) -> bool:
    """Update the trigger mode for a monitored table."""
    allowed = {"delta_version", "cdf", "event", "schedule", "manual"}
    mode = trigger_mode.strip().lower()
    if mode not in allowed:
        return False
    now = datetime.utcnow().isoformat()
    return bool(qry_exec(
        f"UPDATE {MONITOR_TABLE} SET trigger_mode = '{_sanitize(mode)}', updated_at = '{now}' "
        f"WHERE coalesce(table_name, table_fqn) = '{_sanitize(table_fqn)}'",
        token,
        warehouse_id,
    ))
