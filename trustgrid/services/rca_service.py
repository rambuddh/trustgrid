"""
trustgrid/services/rca_service.py
Root-Cause Analysis (RCA) service.

When a table fails QA, an engineer's first question is: "Did this break here,
or did something upstream break and propagate down?"

This service:
  1. Walks upstream lineage from the failing table (up to max_depth hops)
  2. Queries qa_run_results to determine the failure status of each ancestor
  3. Ranks ancestors by how likely they are the origin of the problem
  4. Returns a chain with evidence at each hop

The result lets an engineer see at a glance whether the issue is:
  - Local (only the target table fails → fix the rule or the table itself)
  - Propagated (an upstream source table also fails → fix the source first)
  - Systemic (multiple paths fail → possible pipeline-wide data quality event)
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import Any

import pandas as pd

from trustgrid.tg_config import RUN_RESULTS_TABLE
from trustgrid.tg_db import qry, uc_table_lineage
from trustgrid.services.lineage_blast_service import trace_blast_radius

_log = logging.getLogger("trustgrid.rca")


def _sanitize(v: str) -> str:
    return (v or "").replace("'", "''")


def _recent_failure_status(
    table_fqn: str,
    token: str,
    warehouse_id: str,
    lookback_days: int = 7,
) -> dict[str, Any]:
    """
    Query qa_run_results to find the recent failure state of a table.
    Returns {failure_status, failed_rules, last_run_date, pass_rate}.
    """
    describe_sql = f"DESCRIBE TABLE {RUN_RESULTS_TABLE}"
    try:
        cols_df = qry(describe_sql, token, warehouse_id, context=f"rca_describe:{table_fqn}")
        available_cols = {str(x).strip().lower() for x in cols_df.iloc[:, 0].dropna().tolist()} if not cols_df.empty else set()
    except Exception:
        available_cols = set()

    select_cols = ['rule_name', 'status', 'metric_date']
    if 'pass_rate' in available_cols:
        select_cols.append('pass_rate')
    elif 'checked_count' in available_cols and 'failed_count' in available_cols:
        select_cols.extend(['checked_count', 'failed_count'])

    sql = f"""
    SELECT
        {', '.join(select_cols)}
    FROM {RUN_RESULTS_TABLE}
    WHERE table_fqn = '{_sanitize(table_fqn)}'
      AND metric_date >= date_sub(current_date(), {int(lookback_days)})
    ORDER BY metric_date DESC
    """
    try:
        df = qry(sql, token, warehouse_id, context=f"rca_check:{table_fqn}")
    except Exception:
        return {"failure_status": "unknown", "failed_rules": [], "last_run_date": "", "pass_rate": None}

    if df.empty:
        return {"failure_status": "unknown", "failed_rules": [], "last_run_date": "", "pass_rate": None}

    failed = df[df["status"] == "failed"]["rule_name"].dropna().unique().tolist()
    status = "failing" if failed else "passing"
    if "pass_rate" in df.columns:
        pass_rate = float(df["pass_rate"].dropna().mean()) if not df["pass_rate"].dropna().empty else None
    elif {"checked_count", "failed_count"}.issubset(df.columns):
        checked = pd.to_numeric(df["checked_count"], errors='coerce').fillna(0)
        failed_counts = pd.to_numeric(df["failed_count"], errors='coerce').fillna(0)
        total_checked = float(checked.sum())
        pass_rate = ((total_checked - float(failed_counts.sum())) / total_checked) if total_checked > 0 else None
    else:
        pass_rate = None
    last_date = str(df["metric_date"].max()) if "metric_date" in df.columns else ""
    return {
        "failure_status": status,
        "failed_rules": failed[:10],
        "last_run_date": last_date,
        "pass_rate": pass_rate,
    }


def _get_upstream_tables(table_fqn: str, token: str, warehouse_id: str) -> list[str]:
    """Return direct upstream tables from lineage metadata."""
    try:
        lin = uc_table_lineage(table_fqn, token, warehouse_id)
    except Exception:
        return []
    if lin is None or lin.empty:
        return []
    col = "source_table_full_name"
    if col not in lin.columns:
        return []
    return [
        str(t) for t in lin[col].dropna().unique()
        if str(t) != table_fqn and str(t).strip()
    ]


def trace_rca(
    table_fqn: str,
    token: str,
    warehouse_id: str = "",
    max_depth: int = 4,
    lookback_days: int = 7,
) -> dict[str, Any]:
    """
    Back-trace from a failing table through its upstream lineage.

    Returns:
    {
      "root_table": str,
      "rca_chain": [
        {
          "table_fqn": str,
          "depth": int,           # 0 = root (failing) table
          "failure_status": str,  # "failing" | "passing" | "unknown"
          "failed_rules": [str],
          "is_suspected_origin": bool,
          "last_run_date": str,
          "pass_rate": float | None,
        }
      ],
      "suspected_origins": [str],   # tables most likely to be the source
      "diagnosis": str,             # human-readable summary
      "upstream_table_count": int,
    }
    """
    visited: set[str] = set()
    chain: list[dict[str, Any]] = []

    def _walk(fqn: str, depth: int) -> None:
        if depth > max_depth or fqn in visited:
            return
        visited.add(fqn)
        status_info = _recent_failure_status(fqn, token, warehouse_id, lookback_days)
        chain.append({
            "table_fqn": fqn,
            "depth": depth,
            "failure_status": status_info["failure_status"],
            "failed_rules": status_info["failed_rules"],
            "last_run_date": status_info["last_run_date"],
            "pass_rate": status_info["pass_rate"],
            "is_suspected_origin": False,  # filled in below
        })
        if status_info["failure_status"] in ("failing", "unknown"):
            for upstream in _get_upstream_tables(fqn, token, warehouse_id):
                _walk(upstream, depth + 1)

    _walk(table_fqn, depth=0)

    # Determine suspected origins:
    # A table is a suspected origin if it has no upstream failures but it IS failing,
    # meaning the problem originates here rather than being propagated.
    failing_set = {c["table_fqn"] for c in chain if c["failure_status"] == "failing"}
    for node in chain:
        upstreams = _get_upstream_tables(node["table_fqn"], token, warehouse_id)
        upstream_failing = [u for u in upstreams if u in failing_set]
        if node["failure_status"] == "failing" and not upstream_failing:
            node["is_suspected_origin"] = True

    suspected_origins = [c["table_fqn"] for c in chain if c["is_suspected_origin"]]

    # Build a plain-English diagnosis
    if not chain:
        diagnosis = f"No lineage or run history found for {table_fqn}."
    elif not suspected_origins:
        total_failing = len(failing_set)
        if total_failing == 0:
            diagnosis = f"{table_fqn} has no recent failures. No RCA needed."
        else:
            diagnosis = (
                f"{total_failing} table(s) in the lineage are failing. "
                "The origin could not be determined — check all upstream sources."
            )
    elif len(suspected_origins) == 1 and suspected_origins[0] == table_fqn:
        diagnosis = (
            f"The failure appears to originate in {table_fqn} itself — "
            "no upstream tables are failing. Check the table's source data or ETL logic."
        )
    else:
        origins_str = ", ".join(s.split(".")[-1] for s in suspected_origins)
        diagnosis = (
            f"Suspected origin(s): {origins_str}. "
            f"Fix those tables first — failures may be propagating downstream to {table_fqn.split('.')[-1]}."
        )

    return {
        "root_table": table_fqn,
        "rca_chain": chain,
        "suspected_origins": suspected_origins,
        "diagnosis": diagnosis,
        "upstream_table_count": len(chain) - 1,
    }


def rca_summary_for_run(
    run_id: str,
    token: str,
    warehouse_id: str = "",
) -> list[dict[str, Any]]:
    """
    Given a completed run_id, find all failing tables and run RCA for each.
    Returns a list of RCA results, ordered by suspected depth.
    """
    sql = f"""
    SELECT DISTINCT table_fqn
    FROM {RUN_RESULTS_TABLE}
    WHERE run_id = '{_sanitize(run_id)}' AND status = 'failed'
    """
    try:
        df = qry(sql, token, warehouse_id, context="rca_for_run")
    except Exception:
        return []

    results = []
    for fqn in df["table_fqn"].dropna().unique():
        fqn = str(fqn)
        if not fqn.strip():
            continue
        try:
            rca = trace_rca(fqn, token, warehouse_id)
            results.append(rca)
        except Exception as exc:
            _log.warning("RCA failed for %s: %s", fqn, exc)

    return sorted(results, key=lambda r: len(r.get("rca_chain", [])), reverse=True)
