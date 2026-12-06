"""
trustgrid/services/known_issue_service.py
Manages persistent issue acknowledgments.

An issue becomes "known" when a user explicitly acknowledges it.
Once acknowledged:
  - It won't trigger repeated Slack/JIRA alerts
  - The Failed Records and Monitoring UIs show a "Known Issue" badge
  - An optional expiry date auto-reactivates alerting after a deadline

The service also computes whether a failure has been PERSISTENTLY failing
for N+ consecutive days (surfaced as a flag for engineers to notice).
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any

import pandas as pd

from trustgrid.tg_config import KNOWN_ISSUES_TABLE, KNOWN_ISSUE_PERSIST_DAYS, RUN_RESULTS_TABLE
from trustgrid.tg_db import qry, qry_exec

_log = logging.getLogger("trustgrid.known_issue")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize(v: str) -> str:
    return (v or "").replace("'", "''")

_KNOWN_ISSUES_TABLE_AVAILABLE: bool | None = None


def _known_issues_table_exists(token: str, warehouse_id: str = "") -> bool:
    global _KNOWN_ISSUES_TABLE_AVAILABLE

    if _KNOWN_ISSUES_TABLE_AVAILABLE is not None:
        return _KNOWN_ISSUES_TABLE_AVAILABLE

    try:
        parts = str(KNOWN_ISSUES_TABLE).split(".")
        if len(parts) != 3:
            _KNOWN_ISSUES_TABLE_AVAILABLE = False
            return False

        catalog, schema, table = parts
        df = qry(
            f"SHOW TABLES IN {catalog}.{schema}",
            token,
            warehouse_id,
            context="known_issues_table_exists",
        )
        if df.empty:
            _KNOWN_ISSUES_TABLE_AVAILABLE = False
            return False

        name_col = "tableName" if "tableName" in df.columns else "table_name" if "table_name" in df.columns else None
        if not name_col:
            _KNOWN_ISSUES_TABLE_AVAILABLE = False
            return False

        names = {str(v).strip().lower() for v in df[name_col].tolist()}
        _KNOWN_ISSUES_TABLE_AVAILABLE = table.strip().lower() in names
        return _KNOWN_ISSUES_TABLE_AVAILABLE
    except Exception:
        _KNOWN_ISSUES_TABLE_AVAILABLE = False
        return False

# ---------------------------------------------------------------------------
# Core acknowledgment CRUD
# ---------------------------------------------------------------------------

def acknowledge_failure(
    table_fqn: str,
    token: str,
    warehouse_id: str = "",
    rule_id: str = "",
    mapping_id: str = "",
    column_name: str = "",
    notes: str = "",
    expires_at: str = "",
    jira_key: str = "",
    confluence_page_id: str = "",
    acknowledged_by: str = "app_user",
) -> str:
    """
    Acknowledge a persistent failure. Returns the new known_issue_id.
    Idempotent: if an active acknowledgment already exists for the same
    table+rule+mapping, updates it rather than inserting a duplicate.
    """
    if not _known_issues_table_exists(token, warehouse_id):
        return ""
    existing = _find_active(table_fqn, rule_id, mapping_id, token, warehouse_id)
    now = _now()

    if existing:
        kid = existing["known_issue_id"]
        qry_exec(
            f"""UPDATE {KNOWN_ISSUES_TABLE}
                SET notes='{_sanitize(notes)}', expires_at='{_sanitize(expires_at)}',
                    jira_key='{_sanitize(jira_key)}',
                    confluence_page_id='{_sanitize(confluence_page_id)}',
                    updated_at='{now}'
                WHERE known_issue_id='{kid}'""",
            token, warehouse_id, context="update_known_issue",
        )
        return kid

    kid = str(uuid.uuid4())
    qry_exec(
        f"""INSERT INTO {KNOWN_ISSUES_TABLE}
              (known_issue_id, rule_id, mapping_id, table_fqn, column_name,
               acknowledged_by, acknowledged_at, notes, expires_at,
               jira_key, confluence_page_id, is_active,
               first_seen_date, last_seen_date, consecutive_days,
               created_at, updated_at)
            VALUES
              ('{kid}', '{_sanitize(rule_id)}', '{_sanitize(mapping_id)}',
               '{_sanitize(table_fqn)}', '{_sanitize(column_name)}',
               '{_sanitize(acknowledged_by)}', '{now}',
               '{_sanitize(notes)}', '{_sanitize(expires_at)}',
               '{_sanitize(jira_key)}', '{_sanitize(confluence_page_id)}',
               TRUE, '{now[:10]}', '{now[:10]}', 0,
               '{now}', '{now}')""",
        token, warehouse_id, context="insert_known_issue",
    )
    return kid


def resolve_known_issue(
    known_issue_id: str,
    token: str,
    warehouse_id: str = "",
) -> bool:
    """Mark a known issue as resolved (is_active=FALSE)."""
    if not _known_issues_table_exists(token, warehouse_id):
        return False
    now = _now()
    return qry_exec(
        f"""UPDATE {KNOWN_ISSUES_TABLE}
            SET is_active=FALSE, updated_at='{now}'
            WHERE known_issue_id='{_sanitize(known_issue_id)}'""",
        token, warehouse_id, context="resolve_known_issue",
    )


def is_acknowledged(
    table_fqn: str,
    token: str,
    warehouse_id: str = "",
    rule_id: str = "",
    mapping_id: str = "",
) -> bool:
    """
    Return True if there is an active, non-expired acknowledgment for this
    table+rule combination.
    """
    issue = _find_active(table_fqn, rule_id, mapping_id, token, warehouse_id)
    if not issue:
        return False
    # Check expiry
    expires = str(issue.get("expires_at") or "")
    if expires:
        try:
            exp_dt = datetime.fromisoformat(expires.replace("Z", "+00:00"))
            if datetime.now(timezone.utc) > exp_dt:
                # Expired — deactivate silently
                resolve_known_issue(issue["known_issue_id"], token, warehouse_id)
                return False
        except Exception:
            pass
    return True

def list_known_issues(
    token: str,
    warehouse_id: str = "",
    table_fqn: str = "",
    active_only: bool = True,
) -> pd.DataFrame:
    """Return all known issues, optionally filtered by table."""
    if not _known_issues_table_exists(token, warehouse_id):
        return pd.DataFrame()

    where_clauses = []
    if active_only:
        where_clauses.append("is_active = TRUE")
    if table_fqn:
        where_clauses.append(f"table_fqn = '{_sanitize(table_fqn)}'")
    where = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    return qry(
        f"SELECT * FROM {KNOWN_ISSUES_TABLE} {where} ORDER BY acknowledged_at DESC",
        token, warehouse_id, context="list_known_issues",
    )

# ---------------------------------------------------------------------------
# Persistence detection — automatic flagging
# ---------------------------------------------------------------------------

def detect_persistent_failures(
    token: str,
    warehouse_id: str = "",
    lookback_days: int | None = None,
) -> pd.DataFrame:
    """
    Scan qa_run_results to find rule+table combos that have been failing
    for KNOWN_ISSUE_PERSIST_DAYS or more consecutive days.

    Returns a DataFrame with columns:
      table_fqn, rule_name, consecutive_failing_days, first_fail_date, last_fail_date
    """
    days = lookback_days or (KNOWN_ISSUE_PERSIST_DAYS + 7)
    sql = f"""
    SELECT
        table_fqn,
        rule_name,
        COUNT(DISTINCT metric_date) AS consecutive_failing_days,
        MIN(metric_date)            AS first_fail_date,
        MAX(metric_date)            AS last_fail_date
    FROM {RUN_RESULTS_TABLE}
    WHERE status = 'failed'
      AND metric_date >= date_sub(current_date(), {int(days)})
    GROUP BY table_fqn, rule_name
    HAVING COUNT(DISTINCT metric_date) >= {KNOWN_ISSUE_PERSIST_DAYS}
    ORDER BY consecutive_failing_days DESC
    """
    try:
        return qry(sql, token, warehouse_id, context="detect_persistent_failures")
    except Exception as exc:
        _log.warning("detect_persistent_failures failed: %s", exc)
        return pd.DataFrame()


def update_persistence_metadata(
    known_issue_id: str,
    consecutive_days: int,
    last_seen_date: str,
    token: str,
    warehouse_id: str = "",
) -> None:
    """Update day-count metadata on a known issue (called by a scheduled job)."""
    if not _known_issues_table_exists(token, warehouse_id):
        return
    now = _now()
    qry_exec(
        f"""UPDATE {KNOWN_ISSUES_TABLE}
            SET consecutive_days={int(consecutive_days)},
                last_seen_date='{_sanitize(last_seen_date)}',
                updated_at='{now}'
            WHERE known_issue_id='{_sanitize(known_issue_id)}'""",
        token, warehouse_id, context="update_persistence_metadata",
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _find_active(
    table_fqn: str,
    rule_id: str,
    mapping_id: str,
    token: str,
    warehouse_id: str,
) -> dict | None:
    if not _known_issues_table_exists(token, warehouse_id):
        return None

    clauses = [f"table_fqn = '{_sanitize(table_fqn)}'", "is_active = TRUE"]
    if rule_id:
        clauses.append(f"rule_id = '{_sanitize(rule_id)}'")
    if mapping_id:
        clauses.append(f"mapping_id = '{_sanitize(mapping_id)}'")

    df = qry(
        f"SELECT * FROM {KNOWN_ISSUES_TABLE} WHERE {' AND '.join(clauses)} LIMIT 1",
        token, warehouse_id, context="find_active_known_issue",
    )
    return df.iloc[0].to_dict() if not df.empty else None
