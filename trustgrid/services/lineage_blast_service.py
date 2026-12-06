"""
trustgrid/services/lineage_blast_service.py
Lineage-aware blast radius analysis.
When a table fails QA, trace downstream tables via Unity Catalog lineage
and return the impact surface.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from trustgrid.tg_db import uc_table_lineage, uc_column_lineage, qry
from trustgrid.tg_config import RUN_RESULTS_TABLE, RULE_METRICS_TABLE


def trace_blast_radius(
    table_fqn: str,
    token: str,
    warehouse_id: str = "",
    max_depth: int = 3,
) -> dict[str, Any]:
    """
    Given a failing table, trace downstream tables that may be affected.
    Recursively explores table lineage up to max_depth.
    """
    downstream = {}  # fqn -> depth
    upstream = {}    # fqn -> depth

    def walk_down(fqn, depth):
        if depth > max_depth or fqn in downstream:
            return
        if fqn != table_fqn:
            downstream[fqn] = depth
        tl = uc_table_lineage(fqn, token, warehouse_id)
        if tl.empty or "target_table_full_name" not in tl.columns:
            return
        for next_fqn in tl["target_table_full_name"].dropna().astype(str).unique():
            if next_fqn != fqn:
                walk_down(next_fqn, depth + 1)

    def walk_up(fqn, depth):
        if depth > max_depth or fqn in upstream:
            return
        if fqn != table_fqn:
            upstream[fqn] = depth
        tl = uc_table_lineage(fqn, token, warehouse_id)
        if tl.empty or "source_table_full_name" not in tl.columns:
            return
        for prev_fqn in tl["source_table_full_name"].dropna().astype(str).unique():
            if prev_fqn != fqn:
                walk_up(prev_fqn, depth + 1)

    walk_down(table_fqn, 0)
    walk_up(table_fqn, 0)

    cl = uc_column_lineage(table_fqn, token, warehouse_id)
    col_mappings = []
    if not cl.empty:
        for _, row in cl.head(50).iterrows():
            src_tbl = str(row.get("source_table_full_name", ""))
            tgt_tbl = str(row.get("target_table_full_name", ""))
            if src_tbl.lower() == table_fqn.lower() and tgt_tbl != table_fqn:
                col_mappings.append({
                    "source_column": str(row.get("source_column_name", "")),
                    "target_table": tgt_tbl,
                    "target_column": str(row.get("target_column_name", "")),
                })

    return {
        "source_table": table_fqn,
        "downstream_tables": [{"fqn": k, "depth": v} for k, v in downstream.items()],
        "upstream_tables": [{"fqn": k, "depth": v} for k, v in upstream.items()],
        "total_blast_radius": len(downstream),
        "affected_column_mappings": col_mappings,
    }


def identify_failing_tables_with_blast(
    token: str,
    warehouse_id: str = "",
    lookback_days: int = 7,
) -> list[dict]:
    """
    Find tables that failed recently AND have downstream dependents.
    Prioritized by blast radius size.
    """
    sql = f"""
    SELECT DISTINCT table_fqn
    FROM {RUN_RESULTS_TABLE}
    WHERE status = 'failed'
      AND metric_date >= date_sub(current_date(), {int(lookback_days)})
    """
    failing = qry(sql, token, warehouse_id)
    if failing.empty:
        return []

    results = []
    for fqn in failing["table_fqn"].dropna().astype(str).unique():
        if not fqn.strip():
            continue
        try:
            blast = trace_blast_radius(fqn, token, warehouse_id)
            if blast["total_blast_radius"] > 0:
                results.append(blast)
        except Exception:
            continue

    return sorted(results, key=lambda r: r["total_blast_radius"], reverse=True)
