from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from trustgrid.tg_config import AUTONOMOUS_DECISIONS_TABLE, AUTONOMY_AUTO_JIRA, AUTONOMY_AUTO_SLACK
from trustgrid.tg_db import json_sql, qry, qry_exec, sql_float, sql_quote
from trustgrid.services.anomaly_service import detect_anomalies
from trustgrid.services.freshness_service import check_stale_tables
from trustgrid.services.incident_service import (
    ensure_autonomous_tables,
    incident_stats,
    summarize_incidents,
    sync_incidents_from_run,
    upsert_incident,
)
from trustgrid.services.learning_service import list_learning_recommendations, refresh_learning_state
from trustgrid.services.uc_sync_service import sync_table_health_to_uc


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record_decision(*, decision_type: str, entity_type: str, entity_key: str, summary: str, action: str, confidence: float, evidence: dict[str, Any], token: str, warehouse_id: str = "") -> None:
    ensure_autonomous_tables(token, warehouse_id)
    qry_exec(
        f"""
        INSERT INTO {AUTONOMOUS_DECISIONS_TABLE}
          (decision_id, decision_type, entity_type, entity_key, decision_summary,
           recommended_action, confidence_score, status, evidence_json, created_at, updated_at)
        VALUES
          ({sql_quote(str(uuid.uuid4()))}, {sql_quote(decision_type)}, {sql_quote(entity_type)}, {sql_quote(entity_key)},
           {sql_quote(summary)}, {sql_quote(action)}, {sql_float(confidence)}, 'open', {json_sql(evidence)},
           {sql_quote(_now())}, {sql_quote(_now())})
        """,
        token,
        warehouse_id,
        context="insert_autonomous_decision",
        raise_on_error=False,
    )


def run_autonomy_cycle(
    token: str,
    warehouse_id: str = "",
    *,
    auto_jira: bool | None = None,
    auto_slack: bool | None = None,
    max_learning_items: int = 20,
    sync_uc_health: bool = True,
) -> dict[str, Any]:
    ensure_autonomous_tables(token, warehouse_id)
    auto_jira = AUTONOMY_AUTO_JIRA if auto_jira is None else bool(auto_jira)
    auto_slack = AUTONOMY_AUTO_SLACK if auto_slack is None else bool(auto_slack)

    learning = refresh_learning_state(token, warehouse_id, max_instances=max_learning_items)
    learning = learning[:max_learning_items]

    uc_sync_results = []
    if sync_uc_health:
        try:
            from trustgrid.tg_config import MONITOR_TABLE
            monitored = qry(f"SELECT DISTINCT table_fqn FROM {MONITOR_TABLE} WHERE is_monitored = true", token, warehouse_id)
            if not monitored.empty:
                for fqn in monitored["table_fqn"].dropna().unique():
                    res = sync_table_health_to_uc(str(fqn), token, warehouse_id)
                    if res.get("ok"):
                        uc_sync_results.append(res)
                        _record_decision(
                            decision_type="uc_sync",
                            entity_type="table",
                            entity_key=str(fqn),
                            summary=f"Synchronized DQ health to UC: {res.get('tag_value')}",
                            action="uc_tag_update",
                            confidence=1.0,
                            evidence=res,
                            token=token,
                            warehouse_id=warehouse_id,
                        )
        except Exception as exc:
            _log.warning("UC health sync failed in autonomy cycle: %s", exc)
    anomalies = detect_anomalies(token, warehouse_id, lookback_days=10, z_threshold=2.2)
    stale_tables = check_stale_tables(token, warehouse_id)

    incident_inputs = []
    for rec in learning:
        if rec.get("suggested_action") != "open_incident":
            continue
        incident_inputs.append({
            "table_fqn": rec.get("table_fqn") or "",
            "rule_name": rec.get("rule_name") or "AI learning incident",
            "severity": "critical" if float(rec.get("latest_failure_rate") or 0) >= 0.5 else "warning",
            "summary": f"{rec.get('rule_name')} on {rec.get('table_fqn')} shows persistent elevated failure rates.",
            "failure_count": max(1, int(round(float(rec.get("latest_failure_rate") or 0) * 100))),
            "evidence": rec,
        })
        _record_decision(
            decision_type="learning",
            entity_type="rule_instance",
            entity_key=str(rec.get("instance_id") or ""),
            summary=f"Escalate {rec.get('rule_name')} on {rec.get('table_fqn')}",
            action="open_incident",
            confidence=min(0.99, max(float(rec.get("latest_failure_rate") or 0), float(rec.get("drift_score") or 0))),
            evidence=rec,
            token=token,
            warehouse_id=warehouse_id,
        )

    for anomaly in anomalies[:10]:
        table_fqn = str(anomaly.get("table_fqn") or "")
        if not table_fqn:
            continue
        incident_inputs.append({
            "table_fqn": table_fqn,
            "rule_name": str(anomaly.get("rule_name") or "anomaly_spike"),
            "severity": str(anomaly.get("severity") or "warning"),
            "summary": str(anomaly.get("message") or f"Anomaly detected on {table_fqn}"),
            "failure_count": max(1, int(anomaly.get("current_value") or 1)),
            "evidence": anomaly,
        })
        _record_decision(
            decision_type="anomaly",
            entity_type="table",
            entity_key=table_fqn,
            summary=str(anomaly.get("message") or f"Anomaly detected on {table_fqn}"),
            action="triage",
            confidence=min(0.99, max(float(anomaly.get("z_score") or 0) / 4.0, 0.35)),
            evidence=anomaly,
            token=token,
            warehouse_id=warehouse_id,
        )

    for stale in stale_tables[:10]:
        table_fqn = str(stale.get("table_fqn") or "")
        if not table_fqn:
            continue
        incident_inputs.append({
            "table_fqn": table_fqn,
            "rule_name": "freshness_guard",
            "severity": "warning" if stale.get("staleness_risk") == "medium" else "critical",
            "summary": f"Freshness risk detected for {table_fqn}",
            "failure_count": max(1, int(float(stale.get("hours_since_refresh") or 1))),
            "evidence": stale,
        })
        _record_decision(
            decision_type="freshness",
            entity_type="table",
            entity_key=table_fqn,
            summary=f"Freshness risk detected for {table_fqn}",
            action="inspect_pipeline",
            confidence=0.7 if stale.get("staleness_risk") == "medium" else 0.9,
            evidence=stale,
            token=token,
            warehouse_id=warehouse_id,
        )

    incident_run_payload = {
        "run_id": f"autonomy::{uuid.uuid4()}",
        "status": "completed",
        "passed_checks": 0,
        "total_checks": len(incident_inputs),
        "failed_checks": len(incident_inputs),
        "details": [
            {
                "status": "failed",
                "known_issue": False,
                "table_fqn": row.get("table_fqn"),
                "rule_name": row.get("rule_name"),
                "severity": row.get("severity"),
                "failure_count": row.get("failure_count"),
                "query": "",
                "column_name": "",
                "compute_mode": "autonomous_engine",
            }
            for row in incident_inputs
        ],
    }
    incidents = sync_incidents_from_run(
        incident_run_payload,
        token,
        warehouse_id,
        auto_jira=auto_jira,
        auto_slack=auto_slack,
    ) if incident_inputs else []

    # Ensure some incidents also carry human-readable summaries even if deduped.
    for payload in incident_inputs:
        upsert_incident(
            table_fqn=payload["table_fqn"],
            rule_name=payload["rule_name"],
            severity=payload["severity"],
            summary=payload["summary"],
            failure_count=int(payload["failure_count"] or 0),
            evidence=payload.get("evidence") or {},
            run_id=incident_run_payload["run_id"],
            token=token,
            warehouse_id=warehouse_id,
        )

    return {
        "run_at": _now(),
        "learning_recommendations": learning,
        "anomalies": anomalies,
        "stale_tables": stale_tables,
        "incidents_created_or_updated": incidents,
        "incident_stats": incident_stats(token, warehouse_id),
        "open_incidents": summarize_incidents(token, warehouse_id),
        "summary": {
            "learning_items": len(learning),
            "anomalies": len(anomalies),
            "stale_tables": len(stale_tables),
            "incidents": len(incidents),
            "uc_health_syncs": len(uc_sync_results),
            "auto_jira": bool(auto_jira),
            "auto_slack": bool(auto_slack),
        },
    }


def build_autonomy_overview(token: str, warehouse_id: str = "") -> dict[str, Any]:
    ensure_autonomous_tables(token, warehouse_id)
    return {
        "incident_stats": incident_stats(token, warehouse_id),
        "open_incidents": summarize_incidents(token, warehouse_id),
        "learning_recommendations": list_learning_recommendations(token, warehouse_id, limit=12),
        "anomaly_preview": detect_anomalies(token, warehouse_id, lookback_days=7, z_threshold=2.5)[:8],
        "stale_preview": check_stale_tables(token, warehouse_id)[:8],
    }
