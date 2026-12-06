"""
trustgrid/services/rule_dependency_service.py
Rule dependency graph — topological ordering for execution.

Rules may declare upstream dependencies (e.g. "run freshness check before
aggregation reconciliation").  This service computes execution waves so the
planner can:
  - run independent rules in parallel
  - skip downstream rules when an upstream has failed
  - detect and reject cycles

Rule dict contract::

    {
        "rule_id": str,
        "rule_name": str,
        "depends_on": list[str],   # rule_ids this rule depends on; may be missing
        ...
    }

Rules whose dependencies are not in the supplied rule set are treated as
external prerequisites — they do not block execution but are surfaced as
`external_deps` in the result so the planner can warn / fetch their status.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any


class DependencyCycleError(ValueError):
    """Raised when the rule dependency graph contains a cycle."""


def _extract_deps(rule: dict) -> list[str]:
    raw = rule.get("depends_on") or []
    if isinstance(raw, str):
        # tolerate comma-separated string stored in SQL TEXT column
        return [p.strip() for p in raw.split(",") if p.strip()]
    if isinstance(raw, (list, tuple, set)):
        return [str(p).strip() for p in raw if str(p).strip()]
    return []


def build_dependency_waves(rules: list[dict]) -> dict[str, Any]:
    """
    Compute execution waves via Kahn's algorithm.

    Returns::
        {
            "waves": list[list[dict]],   # each wave runs after all prior waves
            "cycle": list[str] | None,    # rule_ids in cycle if detected
            "external_deps": list[str],   # rule_ids referenced but not in input
            "rule_count": int,
        }

    Raises:
        DependencyCycleError: if a dependency cycle exists.
    """
    by_id: dict[str, dict] = {str(r.get("rule_id", "")): r for r in rules if r.get("rule_id")}
    indegree: dict[str, int] = {rid: 0 for rid in by_id}
    successors: dict[str, list[str]] = defaultdict(list)
    external: set[str] = set()

    for rid, rule in by_id.items():
        for dep in _extract_deps(rule):
            if dep in by_id:
                successors[dep].append(rid)
                indegree[rid] += 1
            else:
                external.add(dep)

    # Kahn's algorithm — emit rules whose indegree hits zero, in waves
    waves: list[list[dict]] = []
    ready = [rid for rid, deg in indegree.items() if deg == 0]
    seen = 0
    while ready:
        wave = sorted(ready)  # stable order for reproducibility
        waves.append([by_id[rid] for rid in wave])
        seen += len(wave)
        next_ready: list[str] = []
        for rid in wave:
            for succ in successors.get(rid, []):
                indegree[succ] -= 1
                if indegree[succ] == 0:
                    next_ready.append(succ)
        ready = next_ready

    cycle: list[str] | None = None
    if seen < len(by_id):
        cycle = sorted(rid for rid, deg in indegree.items() if deg > 0)
        raise DependencyCycleError(f"Dependency cycle detected among rules: {cycle}")

    return {
        "waves": waves,
        "cycle": cycle,
        "external_deps": sorted(external),
        "rule_count": len(by_id),
    }


def filter_skipped_by_failed_upstream(
    waves: list[list[dict]],
    failed_rule_ids: set[str],
) -> tuple[list[list[dict]], list[dict]]:
    """
    Given waves and the set of rules that failed in prior waves, return
    (remaining_waves_to_run, skipped_rules).  A rule is skipped if any of
    its transitive dependencies failed.
    """
    skipped: list[dict] = []
    run_waves: list[list[dict]] = []
    blocked: set[str] = set(failed_rule_ids)

    for wave in waves:
        current: list[dict] = []
        for rule in wave:
            deps = set(_extract_deps(rule))
            if deps & blocked:
                skipped.append(rule)
                blocked.add(str(rule.get("rule_id", "")))
            else:
                current.append(rule)
        if current:
            run_waves.append(current)

    return run_waves, skipped
