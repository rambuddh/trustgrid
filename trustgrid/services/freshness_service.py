"""
trustgrid/services/freshness_service.py
AI-driven data freshness SLA detection.
Learns refresh patterns from DESCRIBE HISTORY and run metrics,
then suggests optimal freshness windows and alerts on late loads.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from trustgrid.tg_config import MONITOR_TABLE, RULE_METRICS_TABLE
from trustgrid.tg_db import qry, qry_exec


def analyze_table_refresh_pattern(
    table_fqn: str,
    token: str,
    warehouse_id: str = "",
    lookback_days: int = 30,
) -> dict[str, Any]:
    """
    Analyze a table's historical modification pattern using DESCRIBE HISTORY
    to learn when it typically gets updated.
    Returns: {table_fqn, avg_refresh_hour, median_refresh_hour, typical_window,
              suggested_sla_hour, suggested_sla_label, refresh_days, staleness_risk}
    """
    safe_fqn = table_fqn.replace("'", "''")
    sql = f"""
    SELECT
        timestamp,
        version,
        operation
    FROM (DESCRIBE HISTORY {table_fqn})
    WHERE timestamp >= date_sub(current_timestamp(), {int(lookback_days)})
      AND operation IN ('WRITE', 'MERGE', 'DELETE', 'UPDATE', 'OPTIMIZE', 'CREATE OR REPLACE TABLE AS SELECT')
    ORDER BY timestamp ASC
    """
    df = qry(sql, token, warehouse_id)

    if df.empty or len(df) < 2:
        return {
            "table_fqn": table_fqn,
            "avg_refresh_hour": None,
            "median_refresh_hour": None,
            "typical_window": "unknown",
            "suggested_sla_hour": None,
            "suggested_sla_label": "Insufficient history — need at least 2 write operations in the last 30 days.",
            "refresh_count": len(df),
            "staleness_risk": "unknown",
        }

    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df = df.dropna(subset=["timestamp"])
    df["hour"] = df["timestamp"].dt.hour
    df["date"] = df["timestamp"].dt.date

    # Compute daily refresh times
    daily = df.groupby("date")["hour"].min().reset_index()
    avg_hour = float(daily["hour"].mean())
    median_hour = float(daily["hour"].median())
    std_hour = float(daily["hour"].std()) if len(daily) > 2 else 2.0

    # Suggested SLA = median + 1.5 * std (buffer for late loads)
    suggested_sla = min(int(median_hour + 1.5 * std_hour + 0.5), 23)

    # Compute refresh frequency
    dates_with_writes = sorted(daily["date"].tolist())
    if len(dates_with_writes) >= 2:
        gaps = [(dates_with_writes[i+1] - dates_with_writes[i]).days for i in range(len(dates_with_writes) - 1)]
        avg_gap = sum(gaps) / len(gaps)
        if avg_gap <= 1.2:
            freq_label = "daily"
        elif avg_gap <= 2.5:
            freq_label = "~every other day"
        elif avg_gap <= 7.5:
            freq_label = "weekly"
        else:
            freq_label = f"~every {avg_gap:.0f} days"
    else:
        freq_label = "irregular"
        avg_gap = None

    # Staleness risk: check if last write was more than 1.5x the avg gap
    last_write = df["timestamp"].max()
    hours_since = (datetime.utcnow() - last_write.to_pydatetime().replace(tzinfo=None)).total_seconds() / 3600
    if avg_gap and hours_since > avg_gap * 36:  # 1.5x daily gap in hours
        staleness = "high"
    elif avg_gap and hours_since > avg_gap * 24:
        staleness = "medium"
    else:
        staleness = "low"

    window_start = max(int(median_hour - std_hour), 0)
    window_end = min(int(median_hour + std_hour + 0.5), 23)

    return {
        "table_fqn": table_fqn,
        "avg_refresh_hour": round(avg_hour, 1),
        "median_refresh_hour": round(median_hour, 1),
        "typical_window": f"{window_start:02d}:00–{window_end:02d}:00 UTC",
        "suggested_sla_hour": suggested_sla,
        "suggested_sla_label": f"Data should be fresh by {suggested_sla:02d}:00 UTC (based on {len(daily)} observed refresh days).",
        "refresh_frequency": freq_label,
        "refresh_count": len(daily),
        "last_refresh": last_write.isoformat() if pd.notna(last_write) else None,
        "hours_since_refresh": round(hours_since, 1),
        "staleness_risk": staleness,
    }


def bulk_freshness_analysis(
    token: str,
    warehouse_id: str = "",
    lookback_days: int = 30,
) -> list[dict]:
    """
    Analyze freshness patterns for ALL monitored tables.
    Returns a list of freshness analysis dicts.
    """
    monitored = qry(
        f"SELECT table_name FROM {MONITOR_TABLE} WHERE is_monitored = true",
        token, warehouse_id,
    )
    if monitored.empty:
        return []

    results = []
    for _, row in monitored.iterrows():
        fqn = str(row.get("table_name", "")).strip()
        if not fqn:
            continue
        try:
            analysis = analyze_table_refresh_pattern(fqn, token, warehouse_id, lookback_days)
            results.append(analysis)
        except Exception as e:
            results.append({
                "table_fqn": fqn,
                "staleness_risk": "error",
                "suggested_sla_label": f"Could not analyze: {e}",
            })

    return sorted(results, key=lambda r: {"high": 0, "medium": 1, "low": 2, "unknown": 3, "error": 4}.get(r.get("staleness_risk", "unknown"), 5))


def check_stale_tables(
    token: str,
    warehouse_id: str = "",
) -> list[dict]:
    """
    Quick check: which monitored tables haven't refreshed within their expected window.
    Returns only tables with staleness_risk = high or medium.
    """
    all_freshness = bulk_freshness_analysis(token, warehouse_id, lookback_days=14)
    return [r for r in all_freshness if r.get("staleness_risk") in ("high", "medium")]
