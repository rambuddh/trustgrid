from __future__ import annotations

from typing import Any

from trustgrid.domain.models import ExecutionPlan
from trustgrid.execution.planner import build_execution_plan
from trustgrid.rules.repository import list_rule_instances, sync_legacy_catalog
from trustgrid.services.fk_lineage_service import discover_fk_candidates


def _dedupe_strs(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        item = str(value or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _collect_table_fqns(plan: ExecutionPlan, instances: list[dict[str, Any]]) -> list[str]:
    direct = [target.table_fqn for target in plan.targets if target.table_fqn]
    from_instances = [str(row.get("table_fqn") or "") for row in instances]
    return _dedupe_strs(direct + from_instances)



def _resolve_instances_from_plan(plan: ExecutionPlan, token: str, warehouse_id: str = "") -> list[dict[str, Any]]:
    resolved: list[dict[str, Any]] = []
    for target in plan.targets:
        if target.instance_id:
            resolved.append({"instance_id": target.instance_id, "table_fqn": target.table_fqn, "column_name": target.column_name})
            continue
        if not target.table_fqn:
            continue
        resolved.extend(list_rule_instances(token, warehouse_id, table_fqn=target.table_fqn, status="active"))
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in resolved:
        key = str(item.get("instance_id") or "") or f"{item.get('table_fqn','')}|{item.get('column_name','')}"
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def build_canonical_execution_bundle(request: dict[str, Any], *, token: str, warehouse_id: str = "", auto_sync_legacy: bool = True) -> dict[str, Any]:
    if auto_sync_legacy:
        sync_legacy_catalog(token, warehouse_id, limit=0)
    plan = build_execution_plan(request)
    instances = _resolve_instances_from_plan(plan, token, warehouse_id)
    tables = _collect_table_fqns(plan, instances)
    fk_candidates = discover_fk_candidates(tables, token, warehouse_id) if tables else []
    linked_tables = _dedupe_strs([str(edge.get("source_table") or "") for edge in fk_candidates] + [str(edge.get("ref_table") or "") for edge in fk_candidates])
    metadata = dict(plan.metadata)
    metadata.update({
        "resolved_instance_count": len(instances),
        "table_count": len(tables),
        "cross_table_edge_count": len(fk_candidates),
        "linked_table_count": len(linked_tables),
    })
    plan.metadata = metadata
    return {
        "plan": plan.to_dict(),
        "resolved_instances": instances,
        "resolved_table_fqns": tables,
        "cross_table_edges": fk_candidates,
        "linked_tables": linked_tables,
    }


__all__ = ["build_canonical_execution_bundle"]
