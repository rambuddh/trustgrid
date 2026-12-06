from __future__ import annotations

from typing import Any

from trustgrid.tg_execution import (
    build_scope_key as legacy_build_scope_key,
    resolve_execution_expression,
    resolve_run_scope,
    resolve_scope_resolution,
)
from trustgrid.domain.models import ExecutionPlan, ExecutionTarget


def _clean_list(values: list[Any] | None) -> list[str]:
    return [str(v).strip() for v in (values or []) if str(v).strip()]


def collect_targets(request: dict[str, Any]) -> list[ExecutionTarget]:
    tables = _clean_list(request.get("selected_table_fqns"))
    mappings = _clean_list(request.get("selected_mapping_ids"))
    rules = _clean_list(request.get("selected_rule_ids"))
    instances = _clean_list(request.get("selected_instance_ids"))

    targets: list[ExecutionTarget] = []
    for table in tables:
        targets.append(ExecutionTarget(table_fqn=table))
    for mapping_id in mappings:
        targets.append(ExecutionTarget(mapping_id=mapping_id))
    for rule_id in rules:
        targets.append(ExecutionTarget(rule_id=rule_id))
    for instance_id in instances:
        targets.append(ExecutionTarget(instance_id=instance_id))

    if not targets and request.get("table_fqn"):
        targets.append(ExecutionTarget(table_fqn=str(request.get("table_fqn") or "").strip()))

    deduped: list[ExecutionTarget] = []
    seen: set[str] = set()
    for target in targets:
        key = target.scope_identity()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(target)
    return deduped


def build_execution_plan(request: dict[str, Any]) -> ExecutionPlan:
    safe_request = dict(request or {})
    targets = collect_targets(safe_request)
    if "selected_instance_ids" in safe_request:
        safe_request["selected_rule_ids"] = _clean_list(safe_request.get("selected_rule_ids")) + [
            f"instance:{iid}" for iid in _clean_list(safe_request.get("selected_instance_ids"))
        ]

    scope_key = legacy_build_scope_key(safe_request)
    metadata = {
        "selected_table_count": len([t for t in targets if t.table_fqn]),
        "selected_mapping_count": len([t for t in targets if t.mapping_id]),
        "selected_rule_count": len([t for t in targets if t.rule_id]),
        "selected_instance_count": len([t for t in targets if t.instance_id]),
    }
    return ExecutionPlan(
        run_mode=str(safe_request.get("run_mode") or "table"),
        execution_mode=str(safe_request.get("execution_mode") or "sql_warehouse"),
        scope_key=scope_key,
        targets=targets,
        metadata=metadata,
    )


def compute_rule_dependency_waves(
    token: str,
    warehouse_id: str = "",
    rule_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Resolve the supplied rule_ids through rule_dependency_service so the
    executor can run rules in topological waves.  Safe to call with no ids or
    no warehouse — returns a trivial single-wave plan in those cases."""
    clean_ids = _clean_list(rule_ids)
    if not clean_ids:
        return {"waves": [], "wave_rule_ids": [], "external_deps": [], "rule_count": 0, "cycle": None}

    from trustgrid.services.rule_dependency_service import (
        DependencyCycleError,
        build_dependency_waves,
    )

    rules: list[dict[str, Any]] = []
    try:
        from trustgrid.tg_rules import br_list
        df = br_list(token, warehouse_id=warehouse_id)
        if df is not None and not df.empty:
            wanted = set(clean_ids)
            for _, row in df.iterrows():
                rid = str(row.get("rule_id", "")).strip()
                if rid in wanted:
                    rules.append({
                        "rule_id": rid,
                        "rule_name": str(row.get("rule_name", "")),
                        "depends_on": row.get("depends_on") or [],
                    })
    except Exception:
        rules = [{"rule_id": rid, "depends_on": []} for rid in clean_ids]

    # Synthesise entries for ids not found in the catalog so they still plan
    have = {r["rule_id"] for r in rules}
    for rid in clean_ids:
        if rid not in have:
            rules.append({"rule_id": rid, "depends_on": []})

    try:
        result = build_dependency_waves(rules)
        wave_ids = [[str(r.get("rule_id", "")) for r in wave] for wave in result["waves"]]
        return {
            "waves": result["waves"],
            "wave_rule_ids": wave_ids,
            "external_deps": result.get("external_deps", []),
            "rule_count": result.get("rule_count", 0),
            "cycle": None,
        }
    except DependencyCycleError as exc:
        return {"waves": [], "wave_rule_ids": [], "external_deps": [], "rule_count": len(rules), "cycle": str(exc)}


__all__ = [
    "ExecutionPlan",
    "ExecutionTarget",
    "build_execution_plan",
    "collect_targets",
    "compute_rule_dependency_waves",
    "legacy_build_scope_key",
    "resolve_scope_resolution",
    "resolve_run_scope",
    "resolve_execution_expression",
]
