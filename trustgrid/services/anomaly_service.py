"""
trustgrid/services/anomaly_service.py
Statistical anomaly detection on QA metrics.
Detects spikes in null rates, row count changes, failure rates, and value distributions
without requiring explicit rules.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import pandas as pd

from trustgrid.tg_config import RULE_METRICS_TABLE, RUN_RESULTS_TABLE, MONITOR_TABLE
from trustgrid.tg_db import qry, qry_exec


def detect_anomalies(
    token: str,
    warehouse_id: str = "",
    lookback_days: int = 14,
    z_threshold: float = 2.5,
) -> list[dict]:
    """
    Scan recent metrics for statistical anomalies using z-score analysis.
    Returns a list of anomaly dicts: {table_fqn, metric, current_value, mean, stddev, z_score, severity, message}
    """
    sql = f"""
    SELECT
        table_fqn,
        metric_date,
        SUM(checked_count) AS checked,
        SUM(failed_count) AS failed,
        AVG(pass_rate) AS avg_pass_rate
    FROM {RULE_METRICS_TABLE}
    WHERE metric_date >= date_sub(current_date(), {int(lookback_days)})
    GROUP BY table_fqn, metric_date
    ORDER BY table_fqn, metric_date
    """
    df = qry(sql, token, warehouse_id)
    if df.empty:
        return []

    anomalies = []
    for table_fqn, group in df.groupby("table_fqn"):
        if len(group) < 3:
            continue

        # Failure count anomaly
        fail_mean = group["failed"].mean()
        fail_std = group["failed"].std()
        if fail_std > 0:
            latest_fail = group.iloc[-1]["failed"]
            z = (latest_fail - fail_mean) / fail_std
            if abs(z) >= z_threshold:
                sev = "critical" if z >= 3.5 else "warning"
                anomalies.append({
                    "table_fqn": str(table_fqn),
                    "metric": "failure_count",
                    "current_value": float(latest_fail),
                    "mean": round(float(fail_mean), 2),
                    "stddev": round(float(fail_std), 2),
                    "z_score": round(float(z), 2),
                    "severity": sev,
                    "message": f"Failure count {int(latest_fail)} is {abs(z):.1f}σ {'above' if z > 0 else 'below'} the {lookback_days}-day mean ({fail_mean:.0f}).",
                    "detected_at": datetime.utcnow().isoformat(),
                })

        # Pass rate drop anomaly
        pr_mean = group["avg_pass_rate"].mean()
        pr_std = group["avg_pass_rate"].std()
        if pr_std > 0:
            latest_pr = group.iloc[-1]["avg_pass_rate"]
            z = (latest_pr - pr_mean) / pr_std
            if z <= -z_threshold:  # Only care about drops
                sev = "critical" if z <= -3.5 else "warning"
                anomalies.append({
                    "table_fqn": str(table_fqn),
                    "metric": "pass_rate_drop",
                    "current_value": round(float(latest_pr), 2),
                    "mean": round(float(pr_mean), 2),
                    "stddev": round(float(pr_std), 2),
                    "z_score": round(float(z), 2),
                    "severity": sev,
                    "message": f"Pass rate dropped to {latest_pr:.1f}% — {abs(z):.1f}σ below the {lookback_days}-day mean ({pr_mean:.1f}%).",
                    "detected_at": datetime.utcnow().isoformat(),
                })

        # Row count volatility (checked_count as proxy)
        chk_mean = group["checked"].mean()
        chk_std = group["checked"].std()
        if chk_std > 0 and chk_mean > 0:
            latest_chk = group.iloc[-1]["checked"]
            z = (latest_chk - chk_mean) / chk_std
            if abs(z) >= z_threshold:
                direction = "spike" if z > 0 else "drop"
                anomalies.append({
                    "table_fqn": str(table_fqn),
                    "metric": f"check_count_{direction}",
                    "current_value": float(latest_chk),
                    "mean": round(float(chk_mean), 2),
                    "stddev": round(float(chk_std), 2),
                    "z_score": round(float(z), 2),
                    "severity": "warning",
                    "message": f"Check count {direction} to {int(latest_chk)} — {abs(z):.1f}σ from the {lookback_days}-day mean ({chk_mean:.0f}).",
                    "detected_at": datetime.utcnow().isoformat(),
                })

    return sorted(anomalies, key=lambda a: abs(a["z_score"]), reverse=True)


def compute_coverage_score(token: str, table_fqn: str) -> dict:
    """
    Compute a 0-100 quality coverage score for a table based on:
    - How many columns have at least one active rule mapping
    - Whether PK/unique columns are covered
    - Whether date/freshness columns are covered
    - Rule type diversity
    """
    from trustgrid.tg_db import uc_table_details
    from trustgrid.tg_rules import map_list

    detail = uc_table_details(table_fqn, token)
    all_columns = [c["name"] for c in detail.get("columns", [])]
    total_cols = max(len(all_columns), 1)

    maps = map_list(token)
    if maps.empty:
        return {"table_fqn": table_fqn, "score": 0, "covered_columns": 0, "total_columns": total_cols, "rule_types": [], "gaps": ["No rule mappings exist for this table."]}

    table_maps = maps[maps["table_fqn"].astype(str).str.lower() == table_fqn.lower()]
    if table_maps.empty:
        return {"table_fqn": table_fqn, "score": 0, "covered_columns": 0, "total_columns": total_cols, "rule_types": [], "gaps": ["No rule mappings exist for this table."]}

    active_maps = table_maps[table_maps.get("effective_status", "") == "active"]
    covered_cols = set(active_maps["column_name"].dropna().astype(str).tolist()) - {"_table_level", ""}
    rule_types = set(active_maps.get("category", pd.Series(dtype=str)).dropna().astype(str).tolist())

    col_coverage = len(covered_cols) / total_cols * 40  # 40 points for column coverage
    type_diversity = min(len(rule_types), 5) / 5 * 30  # 30 points for rule type diversity

    # Key column bonus (PK, date columns)
    key_cols = [c for c in all_columns if any(kw in c.lower() for kw in ("id", "key", "pk", "uuid"))]
    date_cols = [c for c in all_columns if any(kw in c.lower() for kw in ("date", "time", "ts", "created", "updated"))]
    key_covered = len(set(key_cols) & covered_cols) / max(len(key_cols), 1) * 15
    date_covered = len(set(date_cols) & covered_cols) / max(len(date_cols), 1) * 15

    score = int(min(col_coverage + type_diversity + key_covered + date_covered, 100))

    gaps = []
    uncovered = set(all_columns) - covered_cols
    if uncovered:
        important_uncovered = [c for c in uncovered if any(kw in c.lower() for kw in ("id", "key", "date", "amount", "status", "name", "email"))]
        if important_uncovered:
            gaps.append(f"Important columns without rules: {', '.join(important_uncovered[:5])}")
    if "not_null" not in rule_types:
        gaps.append("No NOT NULL rules defined")
    if "unique" not in rule_types:
        gaps.append("No uniqueness rules defined")
    if "freshness" not in rule_types and date_cols:
        gaps.append("No freshness rules despite date/timestamp columns")

    return {
        "table_fqn": table_fqn,
        "score": score,
        "covered_columns": len(covered_cols),
        "total_columns": total_cols,
        "rule_types": sorted(rule_types),
        "gaps": gaps,
    }
