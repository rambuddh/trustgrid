"""
trustgrid/services/lineage_plan_service.py
Lineage-driven multi-table QA plan generator.

Given a target (gold-layer) table, trace upstream through Unity Catalog lineage
and produce a structured QA plan that covers:
  - upstream freshness per layer (bronze/silver/gold)
  - referential integrity between parent/child joins (via FK discovery)
  - aggregation reconciliation (gold row counts / sums vs upstream)
  - business-threshold validation on the target

The plan is structured so the Rule Studio / Cross-Table surface can one-click
promote the recommended checks into template/instance records.

Output contract::

    {
        "target_table": str,
        "upstream_tables": list[str],         # ordered by depth from target
        "max_depth_reached": int,
        "layers": { table_fqn: 'bronze'|'silver'|'gold'|'unknown' },
        "fk_candidates": list[dict],          # from fk_lineage_service
        "recommended_checks": list[dict],     # each: {kind, table_fqn, parent_fqn?, rationale, priority}
        "summary": str,                       # human-readable plan summary
    }

The generator is stateless and does not write to any Delta table — callers
decide what to persist.
"""
from __future__ import annotations

from typing import Any


_CHECK_KINDS = (
    "freshness",
    "row_count_watermark",
    "referential_integrity",
    "orphan_detection",
    "temporal_ordering",
    "aggregation_reconciliation",
    "business_threshold",
    "single_parent_cardinality",
)


def _infer_layer(table_fqn: str) -> str:
    """Heuristic layer inference from schema / table naming."""
    lower = table_fqn.lower()
    for marker, layer in (("bronze", "bronze"), ("silver", "silver"), ("gold", "gold"),
                          ("raw", "bronze"), ("staging", "bronze"),
                          ("dim_", "silver"), ("fact_", "silver"),
                          ("_mart", "gold"), ("_agg", "gold"), ("_report", "gold")):
        if marker in lower:
            return layer
    return "unknown"


def _walk_upstream(
    root: str,
    token: str,
    warehouse_id: str,
    max_depth: int,
) -> tuple[list[str], int]:
    """BFS upstream walk using rca_service._get_upstream_tables.  Returns
    (ordered_unique_upstream_list, max_depth_reached)."""
    from trustgrid.services.rca_service import _get_upstream_tables

    visited: set[str] = {root}
    order: list[str] = []
    frontier: list[tuple[str, int]] = [(root, 0)]
    max_seen = 0
    while frontier:
        node, depth = frontier.pop(0)
        if depth > max_depth:
            continue
        max_seen = max(max_seen, depth)
        if depth > 0:
            order.append(node)
        try:
            ups = _get_upstream_tables(node, token, warehouse_id) or []
        except Exception:
            ups = []
        for u in ups:
            if u and u not in visited:
                visited.add(u)
                frontier.append((u, depth + 1))
    return order, max_seen


def generate_lineage_qa_plan(
    target_table: str,
    token: str,
    warehouse_id: str = "",
    max_depth: int = 4,
) -> dict[str, Any]:
    """Return a structured QA plan anchored at ``target_table``.  See module
    docstring for output contract.  Safe to call with no lineage (returns a
    plan scoped to the target only)."""
    if not target_table or not str(target_table).strip():
        return {
            "target_table": "",
            "upstream_tables": [],
            "max_depth_reached": 0,
            "layers": {},
            "fk_candidates": [],
            "recommended_checks": [],
            "summary": "No target table provided.",
        }

    upstream, depth = _walk_upstream(target_table, token, warehouse_id, max_depth)

    # Layer map includes target plus every upstream
    layers: dict[str, str] = {target_table: _infer_layer(target_table)}
    for t in upstream:
        layers[t] = _infer_layer(t)

    # FK discovery across the full table set
    all_tables = [target_table, *upstream]
    fk_candidates: list[dict] = []
    if len(all_tables) > 1:
        try:
            from trustgrid.services.fk_lineage_service import discover_fk_candidates
            fk_candidates = discover_fk_candidates(all_tables, token, warehouse_id) or []
        except Exception:
            fk_candidates = []

    recs: list[dict] = []

    # Freshness checks for every upstream (and the target itself)
    for t in all_tables:
        recs.append({
            "kind": "freshness",
            "table_fqn": t,
            "rationale": f"Ensure {layers.get(t, 'unknown')} layer {t} receives data within its expected SLA before downstream QA runs.",
            "priority": "high" if layers.get(t) in ("bronze", "silver") else "medium",
        })

    # Row-count watermark for bronze/silver sources feeding the target
    for t in upstream:
        recs.append({
            "kind": "row_count_watermark",
            "table_fqn": t,
            "rationale": f"Detect upstream volume shifts in {t} that propagate into {target_table}.",
            "priority": "medium",
        })

    # Cross-table checks derived from FK candidates
    for fk in fk_candidates:
        parent = str(fk.get("parent_fqn") or fk.get("ref_table") or "")
        child = str(fk.get("child_fqn") or fk.get("source_table") or "")
        if not parent or not child:
            continue
        recs.append({
            "kind": "referential_integrity",
            "table_fqn": child,
            "parent_fqn": parent,
            "join_column": fk.get("child_column") or fk.get("source_column") or "",
            "rationale": f"Every row in {child} must reference a valid parent in {parent}.",
            "priority": "critical",
        })
        recs.append({
            "kind": "orphan_detection",
            "table_fqn": parent,
            "child_fqn": child,
            "rationale": f"Flag rows in {parent} without any corresponding children in {child}.",
            "priority": "medium",
        })
        recs.append({
            "kind": "single_parent_cardinality",
            "table_fqn": child,
            "parent_fqn": parent,
            "rationale": f"Each {child} row should map to exactly one {parent}.",
            "priority": "high",
        })
        recs.append({
            "kind": "temporal_ordering",
            "table_fqn": child,
            "parent_fqn": parent,
            "rationale": f"Child event timestamps in {child} must not precede their parent in {parent}.",
            "priority": "medium",
        })

    # Aggregation reconciliation for gold-layer targets
    if layers.get(target_table) == "gold" and upstream:
        recs.append({
            "kind": "aggregation_reconciliation",
            "table_fqn": target_table,
            "sources": upstream[:5],
            "rationale": f"Reconcile aggregated measures in {target_table} against upstream sources to detect silent fan-out or drops.",
            "priority": "critical",
        })

    # Business threshold check anchored at the target
    recs.append({
        "kind": "business_threshold",
        "table_fqn": target_table,
        "rationale": f"Validate downstream-visible metrics on {target_table} against business-defined thresholds.",
        "priority": "high",
    })

    summary = (
        f"Traced {len(upstream)} upstream table(s) from {target_table} "
        f"(max depth {depth}). Generated {len(recs)} recommended checks spanning "
        f"{len(set(r['kind'] for r in recs))} check type(s); "
        f"{len(fk_candidates)} FK relationship(s) informed cross-table rules."
    )

    return {
        "target_table": target_table,
        "upstream_tables": upstream,
        "max_depth_reached": depth,
        "layers": layers,
        "fk_candidates": fk_candidates,
        "recommended_checks": recs,
        "summary": summary,
    }


__all__ = ["generate_lineage_qa_plan", "_CHECK_KINDS"]
