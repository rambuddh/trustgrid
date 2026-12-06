from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from trustgrid.tg_config import (
    ALERT_EVENTS_TABLE,
    AUTONOMOUS_DECISIONS_TABLE,
    AUTONOMY_DEFAULT_OWNER,
    DEFAULT_SLACK_WEBHOOK,
    INCIDENTS_TABLE,
)
from trustgrid.tg_db import json_sql, qry, qry_exec, sql_float, sql_int, sql_quote


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_autonomous_tables(token: str, warehouse_id: str = "") -> None:
    ddls = {
        INCIDENTS_TABLE: f"""
            CREATE TABLE IF NOT EXISTS {INCIDENTS_TABLE} (
                incident_id STRING NOT NULL,
                incident_key STRING,
                table_fqn STRING,
                rule_name STRING,
                severity STRING,
                status STRING,
                summary STRING,
                owner STRING,
                first_seen_at STRING,
                last_seen_at STRING,
                run_id STRING,
                failure_count BIGINT,
                evidence_json STRING,
                jira_key STRING,
                slack_status STRING,
                resolution_notes STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        ALERT_EVENTS_TABLE: f"""
            CREATE TABLE IF NOT EXISTS {ALERT_EVENTS_TABLE} (
                alert_event_id STRING NOT NULL,
                incident_id STRING,
                channel STRING,
                action STRING,
                status STRING,
                payload_json STRING,
                external_ref STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        AUTONOMOUS_DECISIONS_TABLE: f"""
            CREATE TABLE IF NOT EXISTS {AUTONOMOUS_DECISIONS_TABLE} (
                decision_id STRING NOT NULL,
                decision_type STRING,
                entity_type STRING,
                entity_key STRING,
                decision_summary STRING,
                recommended_action STRING,
                confidence_score DOUBLE,
                status STRING,
                evidence_json STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
    }
    for ddl in ddls.values():
        qry_exec(ddl, token, warehouse_id, context="ensure_autonomous_tables", raise_on_error=False)


def _incident_key(table_fqn: str, rule_name: str) -> str:
    return f"{str(table_fqn or '').strip()}::{str(rule_name or '').strip()}".lower()


def upsert_incident(
    *,
    table_fqn: str,
    rule_name: str,
    severity: str = "warning",
    summary: str = "",
    owner: str = "",
    run_id: str = "",
    failure_count: int = 0,
    evidence: dict[str, Any] | None = None,
    status: str = "open",
    token: str,
    warehouse_id: str = "",
) -> dict[str, Any]:
    ensure_autonomous_tables(token, warehouse_id)
    incident_key = _incident_key(table_fqn, rule_name)
    now = _now()
    owner = owner or AUTONOMY_DEFAULT_OWNER or "data-quality"
    evidence = evidence or {}
    existing = qry(
        f"SELECT incident_id, jira_key, slack_status, first_seen_at FROM {INCIDENTS_TABLE} WHERE incident_key = {sql_quote(incident_key)} AND status IN ('open', 'triaged', 'in_progress') ORDER BY updated_at DESC LIMIT 1",
        token,
        warehouse_id,
        context="find_open_incident",
        raise_on_error=False,
    )
    if existing is not None and not existing.empty:
        incident_id = str(existing.iloc[0].get("incident_id") or "")
        qry_exec(
            f"""
            UPDATE {INCIDENTS_TABLE}
            SET severity = {sql_quote(severity)},
                summary = {sql_quote(summary or f'{rule_name} on {table_fqn}')},
                owner = {sql_quote(owner)},
                last_seen_at = {sql_quote(now)},
                run_id = {sql_quote(run_id)},
                failure_count = {sql_int(failure_count)},
                evidence_json = {json_sql(evidence)},
                updated_at = {sql_quote(now)}
            WHERE incident_id = {sql_quote(incident_id)}
            """,
            token,
            warehouse_id,
            context="update_incident",
            raise_on_error=False,
        )
        jira_key = str(existing.iloc[0].get("jira_key") or "")
        slack_status = str(existing.iloc[0].get("slack_status") or "")
        return {"incident_id": incident_id, "incident_key": incident_key, "jira_key": jira_key, "slack_status": slack_status, "created": False}

    incident_id = str(uuid.uuid4())
    qry_exec(
        f"""
        INSERT INTO {INCIDENTS_TABLE}
          (incident_id, incident_key, table_fqn, rule_name, severity, status, summary, owner,
           first_seen_at, last_seen_at, run_id, failure_count, evidence_json, jira_key, slack_status,
           resolution_notes, created_at, updated_at)
        VALUES
          ({sql_quote(incident_id)}, {sql_quote(incident_key)}, {sql_quote(table_fqn)}, {sql_quote(rule_name)},
           {sql_quote(severity)}, {sql_quote(status)}, {sql_quote(summary or f'{rule_name} on {table_fqn}')},
           {sql_quote(owner)}, {sql_quote(now)}, {sql_quote(now)}, {sql_quote(run_id)}, {sql_int(failure_count)},
           {json_sql(evidence)}, '', '', '', {sql_quote(now)}, {sql_quote(now)})
        """,
        token,
        warehouse_id,
        context="insert_incident",
        raise_on_error=False,
    )
    return {"incident_id": incident_id, "incident_key": incident_key, "jira_key": "", "slack_status": "", "created": True}


def record_alert_event(
    *,
    incident_id: str,
    channel: str,
    action: str,
    status: str,
    payload: dict[str, Any] | None = None,
    external_ref: str = "",
    token: str,
    warehouse_id: str = "",
) -> str:
    ensure_autonomous_tables(token, warehouse_id)
    alert_event_id = str(uuid.uuid4())
    now = _now()
    qry_exec(
        f"""
        INSERT INTO {ALERT_EVENTS_TABLE}
          (alert_event_id, incident_id, channel, action, status, payload_json, external_ref, created_at, updated_at)
        VALUES
          ({sql_quote(alert_event_id)}, {sql_quote(incident_id)}, {sql_quote(channel)}, {sql_quote(action)},
           {sql_quote(status)}, {json_sql(payload or {})}, {sql_quote(external_ref)}, {sql_quote(now)}, {sql_quote(now)})
        """,
        token,
        warehouse_id,
        context="insert_alert_event",
        raise_on_error=False,
    )
    return alert_event_id


def list_open_incidents(token: str, warehouse_id: str = "", limit: int = 25) -> list[dict[str, Any]]:
    ensure_autonomous_tables(token, warehouse_id)
    df = qry(
        f"SELECT * FROM {INCIDENTS_TABLE} WHERE status IN ('open', 'triaged', 'in_progress') ORDER BY updated_at DESC LIMIT {int(limit)}",
        token,
        warehouse_id,
        context="list_open_incidents",
        raise_on_error=False,
    )
    if df is None or df.empty:
        return []
    return df.fillna("").to_dict(orient="records")


def incident_stats(token: str, warehouse_id: str = "") -> dict[str, Any]:
    ensure_autonomous_tables(token, warehouse_id)
    df = qry(
        f"SELECT severity, status, COUNT(*) AS incident_count FROM {INCIDENTS_TABLE} GROUP BY severity, status",
        token,
        warehouse_id,
        context="incident_stats",
        raise_on_error=False,
    )
    stats = {
        "open_incidents": 0,
        "critical_open": 0,
        "triaged": 0,
        "resolved": 0,
    }
    if df is None or df.empty:
        return stats
    for _, row in df.iterrows():
        status = str(row.get("status") or "")
        severity = str(row.get("severity") or "")
        count = int(row.get("incident_count") or 0)
        if status in {"open", "triaged", "in_progress"}:
            stats["open_incidents"] += count
        if status == "triaged":
            stats["triaged"] += count
        if status == "resolved":
            stats["resolved"] += count
        if status in {"open", "triaged", "in_progress"} and severity == "critical":
            stats["critical_open"] += count
    return stats


def sync_incidents_from_run(
    run_result: dict[str, Any],
    token: str,
    warehouse_id: str = "",
    *,
    auto_jira: bool = False,
    auto_slack: bool = False,
) -> list[dict[str, Any]]:
    ensure_autonomous_tables(token, warehouse_id)
    created: list[dict[str, Any]] = []
    details = run_result.get("details") or []
    if not details:
        return created

    for item in details:
        if str(item.get("status") or "") != "failed":
            continue
        if item.get("known_issue"):
            continue
        failure_count = int(item.get("failure_count") or 0)
        severity = str(item.get("severity") or "warning")
        table_fqn = str(item.get("table_fqn") or "")
        rule_name = str(item.get("rule_name") or str(item.get("rule_id") or "Unmapped rule"))
        if failure_count <= 0 or not table_fqn:
            continue
        incident = upsert_incident(
            table_fqn=table_fqn,
            rule_name=rule_name,
            severity=severity,
            summary=f"{rule_name} is failing on {table_fqn}",
            run_id=str(run_result.get("run_id") or ""),
            failure_count=failure_count,
            evidence={
                "column_name": item.get("column_name"),
                "query": item.get("query"),
                "compute_mode": item.get("compute_mode"),
                "known_issue": item.get("known_issue"),
            },
            token=token,
            warehouse_id=warehouse_id,
        )
        incident_id = incident.get("incident_id") or ""
        if not incident_id:
            continue
        created.append({**incident, "table_fqn": table_fqn, "rule_name": rule_name, "severity": severity, "failure_count": failure_count})

        if auto_jira:
            try:
                from trustgrid.services.jira_confluence_service import create_jira_ticket
                jira_resp = create_jira_ticket(
                    summary=f"[TrustGrid] {rule_name} failing on {table_fqn}",
                    description=(
                        f"Run ID: {run_result.get('run_id', 'N/A')}\n"
                        f"Table: {table_fqn}\nRule: {rule_name}\n"
                        f"Severity: {severity}\nFailures: {failure_count}\n"
                        "Created by the autonomous quality engine."
                    ),
                    table_fqn=table_fqn,
                    rule_name=rule_name,
                    severity=severity,
                )
                jira_key = str(jira_resp.get("jira_key") or "")
                if jira_key:
                    qry_exec(
                        f"UPDATE {INCIDENTS_TABLE} SET jira_key = {sql_quote(jira_key)}, updated_at = {sql_quote(_now())} WHERE incident_id = {sql_quote(incident_id)}",
                        token,
                        warehouse_id,
                        context="update_incident_jira",
                        raise_on_error=False,
                    )
                    record_alert_event(
                        incident_id=incident_id,
                        channel="jira",
                        action="create",
                        status="sent",
                        payload=jira_resp,
                        external_ref=jira_key,
                        token=token,
                        warehouse_id=warehouse_id,
                    )
            except Exception as exc:
                record_alert_event(
                    incident_id=incident_id,
                    channel="jira",
                    action="create",
                    status="failed",
                    payload={"error": str(exc)},
                    token=token,
                    warehouse_id=warehouse_id,
                )

        if auto_slack and DEFAULT_SLACK_WEBHOOK:
            try:
                from trustgrid.services.policy_service import send_slack_alert
                slack_ok = send_slack_alert(DEFAULT_SLACK_WEBHOOK, {
                    "table_fqn": table_fqn,
                    "failed_checks": failure_count,
                    "passed_checks": max(int(run_result.get("passed_checks") or 0), 0),
                    "total_checks": max(int(run_result.get("total_checks") or 0), failure_count),
                    "status": run_result.get("status") or "partial_success",
                    "run_id": run_result.get("run_id") or "",
                    "trigger_source": "autonomous_engine",
                })
                qry_exec(
                    f"UPDATE {INCIDENTS_TABLE} SET slack_status = {sql_quote('sent' if slack_ok else 'failed')}, updated_at = {sql_quote(_now())} WHERE incident_id = {sql_quote(incident_id)}",
                    token,
                    warehouse_id,
                    context="update_incident_slack",
                    raise_on_error=False,
                )
                record_alert_event(
                    incident_id=incident_id,
                    channel="slack",
                    action="notify",
                    status="sent" if slack_ok else "failed",
                    payload={"table_fqn": table_fqn, "rule_name": rule_name},
                    external_ref="slack_webhook",
                    token=token,
                    warehouse_id=warehouse_id,
                )
            except Exception as exc:
                record_alert_event(
                    incident_id=incident_id,
                    channel="slack",
                    action="notify",
                    status="failed",
                    payload={"error": str(exc)},
                    token=token,
                    warehouse_id=warehouse_id,
                )
    return created


def summarize_incidents(token: str, warehouse_id: str = "") -> list[dict[str, Any]]:
    rows = list_open_incidents(token, warehouse_id, limit=8)
    summary: list[dict[str, Any]] = []
    for row in rows:
        evidence = {}
        try:
            evidence = json.loads(str(row.get("evidence_json") or "{}"))
        except Exception:
            evidence = {}
        summary.append({
            "incident_id": str(row.get("incident_id") or ""),
            "summary": str(row.get("summary") or ""),
            "severity": str(row.get("severity") or "warning"),
            "status": str(row.get("status") or "open"),
            "owner": str(row.get("owner") or AUTONOMY_DEFAULT_OWNER),
            "table_fqn": str(row.get("table_fqn") or ""),
            "rule_name": str(row.get("rule_name") or ""),
            "failure_count": int(row.get("failure_count") or 0),
            "confidence_score": round(min(0.99, max(float(row.get("failure_count") or 0) / 10.0, 0.35)), 2),
            "evidence": evidence,
        })
    return summary
