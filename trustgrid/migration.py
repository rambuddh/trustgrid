"""
trustgrid/migration.py — Schema migration & bootstrap helpers.

Provides backward-compatible schema evolution for TrustGrid Delta tables.
Uses ALTER TABLE ADD COLUMNS instead of assuming CREATE TABLE IF NOT EXISTS
covers all schema changes.
"""
from __future__ import annotations

import logging

from .tg_db import qry, qry_exec

_log = logging.getLogger("trustgrid.migration")


# ---------------------------------------------------------------------------
# Expected columns per table (name -> DDL type)
# ---------------------------------------------------------------------------
_EXPECTED_COLUMNS: dict[str, dict[str, str]] = {}


def register_expected_columns(table_fqn: str, columns: dict[str, str]) -> None:
    """Register expected columns for a table so migrate_table can add missing ones."""
    _EXPECTED_COLUMNS[table_fqn] = dict(columns)


def _get_existing_columns(table_fqn: str, token: str, warehouse_id: str = "") -> set[str]:
    """Return the set of column names currently in a Delta table."""
    try:
        df = qry(f"DESCRIBE TABLE {table_fqn}", token, warehouse_id, context="describe_table")
        if df.empty:
            return set()
        col_name_col = "col_name" if "col_name" in df.columns else df.columns[0]
        return {str(c).strip().lower() for c in df[col_name_col] if str(c).strip() and not str(c).startswith("#")}
    except Exception as exc:
        _log.warning("Could not describe %s: %s", table_fqn, exc)
        return set()


def _table_exists(table_fqn: str, token: str, warehouse_id: str = "") -> bool:
    """Check if a table exists without throwing."""
    try:
        df = qry(f"DESCRIBE TABLE {table_fqn}", token, warehouse_id, context="table_exists_check")
        return not df.empty
    except Exception:
        return False


def migrate_table(table_fqn: str, token: str, warehouse_id: str = "") -> list[str]:
    """
    Add any missing columns to an existing Delta table.
    Returns list of columns that were added.
    """
    expected = _EXPECTED_COLUMNS.get(table_fqn)
    if not expected:
        return []

    if not _table_exists(table_fqn, token, warehouse_id):
        return []

    existing = _get_existing_columns(table_fqn, token, warehouse_id)
    added: list[str] = []

    for col_name, col_type in expected.items():
        if col_name.lower() not in existing:
            sql = f"ALTER TABLE {table_fqn} ADD COLUMNS ({col_name} {col_type})"
            ok = qry_exec(sql, token, warehouse_id, context=f"migrate_add_col:{col_name}")
            if ok:
                added.append(col_name)
                _log.info("Added column %s to %s", col_name, table_fqn)
            else:
                _log.warning("Failed to add column %s to %s", col_name, table_fqn)

    return added


def migrate_all_tables(token: str, warehouse_id: str = "") -> dict[str, list[str]]:
    """Run migrate_table for all registered tables. Returns {table_fqn: [added_columns]}."""
    results: dict[str, list[str]] = {}
    for table_fqn in _EXPECTED_COLUMNS:
        added = migrate_table(table_fqn, token, warehouse_id)
        if added:
            results[table_fqn] = added
    return results


def safe_column_select(
    columns: list[str],
    available: set[str],
    defaults: dict[str, str] | None = None,
) -> str:
    """
    Build a SELECT clause that gracefully handles missing columns.
    For each column in `columns`, if it exists in `available` it is selected as-is;
    otherwise a default expression (from `defaults`) or NULL is used.
    """
    defaults = defaults or {}
    parts: list[str] = []
    for col in columns:
        if col.lower() in {a.lower() for a in available}:
            parts.append(col)
        else:
            fallback = defaults.get(col, "NULL")
            parts.append(f"{fallback} AS {col}")
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# Registration of expected schemas (called at import time)
# ---------------------------------------------------------------------------
def _register_all_schemas() -> None:
    from .tg_config import (
        MONITOR_TABLE,
        FAILED_RECORDS_TABLE,
        RUNS_TABLE,
        RUN_RESULTS_TABLE,
        RULE_METRICS_TABLE,
        BASE_RULES_TABLE,
        TRIGGER_EVENTS_TABLE,
        RULE_TEMPLATES_TABLE,
        RULE_INSTANCES_TABLE,
        RULE_RUNS_TABLE,
        RULE_FAILURES_TABLE,
        RULE_LEARNING_STATE_TABLE,
        ENTITY_RELATIONSHIPS_TABLE,
        INCIDENTS_TABLE,
        ALERT_EVENTS_TABLE,
        AUTONOMOUS_DECISIONS_TABLE,
    )
    from .tg_rules import RULE_VERSIONS_TABLE

    register_expected_columns(MONITOR_TABLE, {
        "table_fqn": "STRING",
        "table_name": "STRING",
        "display_name": "STRING",
        "is_monitored": "BOOLEAN",
        "added_at": "STRING",
        "updated_at": "STRING",
        "criticality": "STRING",
        "check_frequency": "STRING",
        "trigger_mode": "STRING",
        "activation_mode": "STRING",
        "active_rule_count": "INT",
        "run_strategy": "STRING",
        "cdf_enabled": "BOOLEAN",
        "priority": "INT",
        "last_seen_version": "BIGINT",
        "last_processed_version": "BIGINT",
        "last_operation": "STRING",
        "last_event_ts": "TIMESTAMP",
        "last_run_at": "TIMESTAMP",
    })

    register_expected_columns(FAILED_RECORDS_TABLE, {
        "failure_id": "STRING",
        "run_id": "STRING",
        "result_id": "STRING",
        "rule_id": "STRING",
        "mapping_id": "STRING",
        "table_fqn": "STRING",
        "column_name": "STRING",
        "failed_at": "STRING",
        "business_key": "STRING",
        "failed_row_json": "STRING",
        "failure_reason": "STRING",
        "query_text": "STRING",
        "severity": "STRING",
        "created_at": "STRING",
        "updated_at": "STRING",
    })

    register_expected_columns(RUNS_TABLE, {
        "run_id": "STRING",
        "run_mode": "STRING",
        "scope_json": "STRING",
        "requested_at": "STRING",
        "requested_by": "STRING",
        "status": "STRING",
        "total_checks": "INT",
        "passed_checks": "INT",
        "failed_checks": "INT",
        "details_json": "STRING",
        "compute_mode": "STRING",
        "change_status": "STRING",
        "scope_key": "STRING",
        "external_run_id": "STRING",
        "status_message": "STRING",
        "progress_percent": "INT",
        "current_rule_name": "STRING",
        "trigger_source": "STRING",
        "created_at": "STRING",
        "updated_at": "STRING",
    })

    # Rule version history — new table added in this release
    register_expected_columns(RULE_VERSIONS_TABLE, {
        "version_id":     "STRING",
        "rule_id":        "STRING",
        "version_num":    "INT",
        "change_type":    "STRING",
        "changed_by":     "STRING",
        "payload_before": "STRING",
        "payload_after":  "STRING",
        "changed_at":     "STRING",
    })

    # Trigger events — ensure last_processed_version column exists
    register_expected_columns(TRIGGER_EVENTS_TABLE, {
        "trigger_event_id":           "STRING",
        "table_fqn":                  "STRING",
        "detected_version":           "BIGINT",
        "previous_processed_version": "BIGINT",
        "operation_type":             "STRING",
        "trigger_mode":               "STRING",
        "trigger_status":             "STRING",
        "run_id":                     "STRING",
        "error_message":              "STRING",
        "created_at":                 "STRING",
    })

    # Monitored tables — add last_processed_version column if missing
    register_expected_columns(MONITOR_TABLE, {
        "table_fqn":              "STRING",
        "table_name":             "STRING",
        "display_name":           "STRING",
        "is_monitored":           "BOOLEAN",
        "added_at":               "STRING",
        "updated_at":             "STRING",
        "criticality":            "STRING",
        "check_frequency":        "STRING",
        "trigger_mode":           "STRING",
        "activation_mode":        "STRING",
        "active_rule_count":      "INT",
        "run_strategy":           "STRING",
        "cdf_enabled":            "BOOLEAN",
        "priority":               "INT",
        "last_seen_version":      "BIGINT",
        "last_processed_version": "BIGINT",
        "last_operation":         "STRING",
        "last_event_ts":          "TIMESTAMP",
        "last_run_at":            "TIMESTAMP",
        "slack_webhook_url":      "STRING",
        "notify_on_failure":      "BOOLEAN",
    })

    register_expected_columns(RULE_TEMPLATES_TABLE, {
        "template_id": "STRING",
        "template_key": "STRING",
        "name": "STRING",
        "rule_type": "STRING",
        "description": "STRING",
        "parameters_json": "STRING",
        "ai_generated": "BOOLEAN",
        "confidence_score": "DOUBLE",
        "domain": "STRING",
        "layer": "STRING",
        "status": "STRING",
        "source": "STRING",
        "created_at": "STRING",
        "updated_at": "STRING",
    })

    register_expected_columns(RULE_INSTANCES_TABLE, {
        "instance_id": "STRING",
        "instance_key": "STRING",
        "template_id": "STRING",
        "catalog_name": "STRING",
        "schema_name": "STRING",
        "table_name": "STRING",
        "column_name": "STRING",
        "status": "STRING",
        "thresholds_json": "STRING",
        "source_rule_id": "STRING",
        "source_mapping_id": "STRING",
        "created_at": "STRING",
        "updated_at": "STRING",
        "last_approved_by": "STRING",
        "last_approved_at": "STRING",
    })

    register_expected_columns(RULE_RUNS_TABLE, {
        "rule_run_id": "STRING",
        "run_id": "STRING",
        "instance_id": "STRING",
        "run_timestamp": "STRING",
        "delta_version": "BIGINT",
        "status": "STRING",
        "failed_count": "BIGINT",
        "total_count": "BIGINT",
        "table_fqn": "STRING",
        "column_name": "STRING",
        "source_rule_id": "STRING",
        "source_mapping_id": "STRING",
        "query_text": "STRING",
        "compute_mode": "STRING",
        "created_at": "STRING",
        "updated_at": "STRING",
    })

    register_expected_columns(RULE_FAILURES_TABLE, {
        "failure_id": "STRING",
        "run_id": "STRING",
        "rule_run_id": "STRING",
        "instance_id": "STRING",
        "primary_keys_json": "STRING",
        "failure_reason": "STRING",
        "snapshot_json": "STRING",
        "table_fqn": "STRING",
        "column_name": "STRING",
        "source_rule_id": "STRING",
        "source_mapping_id": "STRING",
        "created_at": "STRING",
    })

    register_expected_columns(RULE_LEARNING_STATE_TABLE, {
        "instance_id": "STRING",
        "baseline_metrics_json": "STRING",
        "drift_score": "DOUBLE",
        "noise_score": "DOUBLE",
        "last_updated": "STRING",
        "auto_tuned_thresholds_json": "STRING",
        "last_run_status": "STRING",
        "last_failure_rate": "DOUBLE",
        "run_count": "BIGINT",
        "failure_events": "BIGINT",
    })

    register_expected_columns(ENTITY_RELATIONSHIPS_TABLE, {
        "relationship_id": "STRING",
        "relationship_key": "STRING",
        "left_table": "STRING",
        "left_column": "STRING",
        "right_table": "STRING",
        "right_column": "STRING",
        "join_condition": "STRING",
        "relationship_type": "STRING",
        "confidence_score": "DOUBLE",
        "evidence": "STRING",
        "status": "STRING",
        "source": "STRING",
        "created_by": "STRING",
        "created_at": "STRING",
        "updated_at": "STRING",
    })

    register_expected_columns(INCIDENTS_TABLE, {
        "incident_id": "STRING",
        "incident_key": "STRING",
        "table_fqn": "STRING",
        "rule_name": "STRING",
        "severity": "STRING",
        "status": "STRING",
        "summary": "STRING",
        "owner": "STRING",
        "first_seen_at": "STRING",
        "last_seen_at": "STRING",
        "run_id": "STRING",
        "failure_count": "BIGINT",
        "evidence_json": "STRING",
        "jira_key": "STRING",
        "slack_status": "STRING",
        "resolution_notes": "STRING",
        "created_at": "STRING",
        "updated_at": "STRING",
    })

    register_expected_columns(ALERT_EVENTS_TABLE, {
        "alert_event_id": "STRING",
        "incident_id": "STRING",
        "channel": "STRING",
        "action": "STRING",
        "status": "STRING",
        "payload_json": "STRING",
        "external_ref": "STRING",
        "created_at": "STRING",
        "updated_at": "STRING",
    })

    register_expected_columns(AUTONOMOUS_DECISIONS_TABLE, {
        "decision_id": "STRING",
        "decision_type": "STRING",
        "entity_type": "STRING",
        "entity_key": "STRING",
        "decision_summary": "STRING",
        "recommended_action": "STRING",
        "confidence_score": "DOUBLE",
        "status": "STRING",
        "evidence_json": "STRING",
        "created_at": "STRING",
        "updated_at": "STRING",
    })


_register_all_schemas()
