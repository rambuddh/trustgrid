from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from trustgrid.tg_config import (
    AUTONOMOUS_DECISIONS_TABLE,
    RULE_INSTANCES_TABLE,
    RULE_LEARNING_STATE_TABLE,
    RULE_RUNS_TABLE,
    RULE_TEMPLATES_TABLE,
)
from trustgrid.tg_db import json_sql, qry, qry_exec, sql_float, sql_int, sql_quote
from trustgrid.services.framework_registry_service import ensure_phase1_tables
from trustgrid.services.incident_service import ensure_autonomous_tables


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_json_loads(raw: Any, default: dict[str, Any] | None = None) -> dict[str, Any]:
    default = default or {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw or "{}"))
        return parsed if isinstance(parsed, dict) else default
    except Exception:
        return default


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    mid = len(values) // 2
    if len(values) % 2:
        return float(values[mid])
    return float((values[mid - 1] + values[mid]) / 2.0)


def _std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(variance)


def _recommend_action(drift_score: float, noise_score: float, latest_failure_rate: float, run_count: int) -> tuple[str, str]:
    if latest_failure_rate >= 0.35 and run_count >= 3:
        return "open_incident", "Failure rate is materially elevated and persistent."
    if noise_score >= 0.55:
        return "review_noise", "This rule flips between pass/fail often and may need guardrails or exclusions."
    if drift_score >= 0.45:
        return "tune_threshold", "Recent behavior diverged from baseline; update thresholds or add anomaly-specific coverage."
    return "observe", "Healthy but keep learning from additional runs."


def _build_autotune_payload(latest_failure_rate: float, baseline_rate: float, noise_score: float) -> dict[str, Any]:
    tolerance = max(latest_failure_rate, baseline_rate)
    if tolerance <= 0:
        tolerance = 0.01
    return {
        "suggested_failure_rate_threshold": round(min(max(tolerance * (1.15 + noise_score), 0.005), 0.95), 4),
        "baseline_failure_rate": round(baseline_rate, 4),
        "latest_failure_rate": round(latest_failure_rate, 4),
        "noise_adjustment": round(noise_score, 4),
    }


def ensure_learning_tables(token: str, warehouse_id: str = "") -> None:
    ensure_phase1_tables(token, warehouse_id)
    ensure_autonomous_tables(token, warehouse_id)


def _list_instance_run_history(token: str, warehouse_id: str = "", limit: int = 1500) -> pd.DataFrame:
    ensure_learning_tables(token, warehouse_id)
    sql = f"""
    SELECT
        rr.instance_id,
        rr.run_timestamp,
        rr.status,
        rr.failed_count,
        rr.total_count,
        rr.table_fqn,
        rr.column_name,
        rr.source_rule_id,
        rt.name AS template_name,
        rt.rule_type,
        COALESCE(ri.status, 'active') AS instance_status,
        COALESCE(ri.thresholds_json, '{{}}') AS thresholds_json
    FROM {RULE_RUNS_TABLE} rr
    LEFT JOIN {RULE_INSTANCES_TABLE} ri ON rr.instance_id = ri.instance_id
    LEFT JOIN {RULE_TEMPLATES_TABLE} rt ON ri.template_id = rt.template_id
    ORDER BY rr.run_timestamp DESC
    LIMIT {int(limit)}
    """
    df = qry(sql, token, warehouse_id, context="learning_history", raise_on_error=False)
    return df if df is not None else pd.DataFrame()


def refresh_learning_state(token: str, warehouse_id: str = "", max_instances: int = 80) -> list[dict[str, Any]]:
    df = _list_instance_run_history(token, warehouse_id)
    if df.empty:
        return []

    results: list[dict[str, Any]] = []
    df = df.copy()
    df["failed_count"] = pd.to_numeric(df.get("failed_count"), errors="coerce").fillna(0)
    df["total_count"] = pd.to_numeric(df.get("total_count"), errors="coerce").replace(0, 1).fillna(1)
    df["failure_rate"] = df["failed_count"] / df["total_count"]
    df["run_timestamp"] = pd.to_datetime(df.get("run_timestamp"), errors="coerce")

    for instance_id, group in df.groupby("instance_id"):
        if not instance_id:
            continue
        group = group.sort_values("run_timestamp")
        rates = [float(v) for v in group["failure_rate"].fillna(0.0).tolist()]
        if not rates:
            continue
        baseline_values = rates[:-1] if len(rates) > 1 else rates
        baseline_rate = float(sum(baseline_values) / max(len(baseline_values), 1))
        latest_rate = float(rates[-1])
        rate_std = _std(baseline_values)
        drift_score = min(1.0, abs(latest_rate - baseline_rate) / max(rate_std + 0.05, 0.05))
        flip_events = 0
        for idx in range(1, len(rates)):
            prev_failed = rates[idx - 1] > 0
            cur_failed = rates[idx] > 0
            if prev_failed != cur_failed:
                flip_events += 1
        noise_score = min(1.0, flip_events / max(len(rates) - 1, 1))
        action, rationale = _recommend_action(drift_score, noise_score, latest_rate, len(rates))
        autotune = _build_autotune_payload(latest_rate, baseline_rate, noise_score)
        baseline_metrics = {
            "baseline_failure_rate": round(baseline_rate, 4),
            "median_failure_rate": round(_median(baseline_values), 4),
            "recent_failure_rates": [round(v, 4) for v in rates[-7:]],
            "run_count": len(rates),
            "failed_runs": int(sum(1 for v in rates if v > 0)),
            "rate_stddev": round(rate_std, 4),
        }
        now = _now()
        qry_exec(
            f"""
            MERGE INTO {RULE_LEARNING_STATE_TABLE} t
            USING (
              SELECT
                {sql_quote(instance_id)} AS instance_id,
                {json_sql(baseline_metrics)} AS baseline_metrics_json,
                {sql_float(drift_score)} AS drift_score,
                {sql_float(noise_score)} AS noise_score,
                {sql_quote(now)} AS last_updated,
                {json_sql(autotune)} AS auto_tuned_thresholds_json,
                {sql_quote(str(group.iloc[-1].get('status') or ''))} AS last_run_status,
                {sql_float(latest_rate)} AS last_failure_rate,
                {sql_int(len(rates))} AS run_count,
                {sql_int(sum(1 for v in rates if v > 0))} AS failure_events
            ) s
            ON t.instance_id = s.instance_id
            WHEN MATCHED THEN UPDATE SET
              baseline_metrics_json = s.baseline_metrics_json,
              drift_score = s.drift_score,
              noise_score = s.noise_score,
              last_updated = s.last_updated,
              auto_tuned_thresholds_json = s.auto_tuned_thresholds_json,
              last_run_status = s.last_run_status,
              last_failure_rate = s.last_failure_rate,
              run_count = s.run_count,
              failure_events = s.failure_events
            WHEN NOT MATCHED THEN INSERT *
            """,
            token,
            warehouse_id,
            context="merge_learning_state",
            raise_on_error=False,
        )

        decision_summary = f"{group.iloc[-1].get('template_name') or 'Rule'} on {group.iloc[-1].get('table_fqn') or 'unknown table'}"
        if action != "observe":
            decision_id = str(uuid.uuid4())
            qry_exec(
                f"""
                INSERT INTO {AUTONOMOUS_DECISIONS_TABLE}
                  (decision_id, decision_type, entity_type, entity_key, decision_summary,
                   recommended_action, confidence_score, status, evidence_json, created_at, updated_at)
                VALUES
                  ({sql_quote(decision_id)}, 'learning', 'rule_instance', {sql_quote(str(instance_id))},
                   {sql_quote(decision_summary)}, {sql_quote(action)},
                   {sql_float(min(0.99, max(drift_score, noise_score, latest_rate)))}, 'open',
                   {json_sql({"rationale": rationale, "baseline": baseline_metrics, "autotune": autotune})},
                   {sql_quote(now)}, {sql_quote(now)})
                """,
                token,
                warehouse_id,
                context="insert_learning_decision",
                raise_on_error=False,
            )
        results.append({
            "instance_id": str(instance_id),
            "table_fqn": str(group.iloc[-1].get("table_fqn") or ""),
            "column_name": str(group.iloc[-1].get("column_name") or ""),
            "rule_name": str(group.iloc[-1].get("template_name") or group.iloc[-1].get("source_rule_id") or "Unknown rule"),
            "rule_type": str(group.iloc[-1].get("rule_type") or "custom_sql"),
            "run_count": len(rates),
            "latest_failure_rate": round(latest_rate, 4),
            "baseline_failure_rate": round(baseline_rate, 4),
            "drift_score": round(drift_score, 4),
            "noise_score": round(noise_score, 4),
            "suggested_action": action,
            "rationale": rationale,
            "auto_tuned_thresholds": autotune,
        })

    results.sort(key=lambda row: (row.get("suggested_action") != "open_incident", -float(row.get("drift_score") or 0), -float(row.get("latest_failure_rate") or 0)))
    return results[: max(1, int(max_instances))]


def list_learning_recommendations(token: str, warehouse_id: str = "", limit: int = 25) -> list[dict[str, Any]]:
    refreshed = refresh_learning_state(token, warehouse_id, max_instances=limit)
    if refreshed:
        return refreshed[:limit]

    sql = f"""
    SELECT
        ls.instance_id,
        ri.catalog_name,
        ri.schema_name,
        ri.table_name,
        ri.column_name,
        rt.name AS rule_name,
        rt.rule_type,
        ls.drift_score,
        ls.noise_score,
        ls.last_failure_rate,
        ls.run_count,
        ls.baseline_metrics_json,
        ls.auto_tuned_thresholds_json
    FROM {RULE_LEARNING_STATE_TABLE} ls
    LEFT JOIN {RULE_INSTANCES_TABLE} ri ON ls.instance_id = ri.instance_id
    LEFT JOIN {RULE_TEMPLATES_TABLE} rt ON ri.template_id = rt.template_id
    ORDER BY ls.drift_score DESC, ls.last_failure_rate DESC
    LIMIT {int(limit)}
    """
    df = qry(sql, token, warehouse_id, context="list_learning_recommendations", raise_on_error=False)
    if df is None or df.empty:
        return []
    rows: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        table_fqn = ".".join([str(row.get("catalog_name") or ""), str(row.get("schema_name") or ""), str(row.get("table_name") or "")]).strip(".")
        baseline = _safe_json_loads(row.get("baseline_metrics_json"))
        latest_failure_rate = float(row.get("last_failure_rate") or 0.0)
        drift_score = float(row.get("drift_score") or 0.0)
        noise_score = float(row.get("noise_score") or 0.0)
        action, rationale = _recommend_action(drift_score, noise_score, latest_failure_rate, int(row.get("run_count") or 0))
        rows.append({
            "instance_id": str(row.get("instance_id") or ""),
            "table_fqn": table_fqn,
            "column_name": str(row.get("column_name") or ""),
            "rule_name": str(row.get("rule_name") or "Unknown rule"),
            "rule_type": str(row.get("rule_type") or "custom_sql"),
            "run_count": int(row.get("run_count") or 0),
            "latest_failure_rate": round(latest_failure_rate, 4),
            "baseline_failure_rate": round(float(baseline.get("baseline_failure_rate") or 0.0), 4),
            "drift_score": round(drift_score, 4),
            "noise_score": round(noise_score, 4),
            "suggested_action": action,
            "rationale": rationale,
            "auto_tuned_thresholds": _safe_json_loads(row.get("auto_tuned_thresholds_json")),
        })
    return rows
