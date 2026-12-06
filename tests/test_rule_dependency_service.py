from __future__ import annotations

import pytest

from trustgrid.services.rule_dependency_service import (
    DependencyCycleError,
    build_dependency_waves,
    filter_skipped_by_failed_upstream,
)


def _rule(rid: str, deps: list[str] | None = None) -> dict:
    return {"rule_id": rid, "rule_name": f"r_{rid}", "depends_on": deps or []}


def test_independent_rules_produce_single_wave():
    rules = [_rule("a"), _rule("b"), _rule("c")]
    result = build_dependency_waves(rules)
    assert result["rule_count"] == 3
    assert len(result["waves"]) == 1
    assert {r["rule_id"] for r in result["waves"][0]} == {"a", "b", "c"}
    assert result["external_deps"] == []


def test_linear_chain_produces_ordered_waves():
    rules = [_rule("a"), _rule("b", ["a"]), _rule("c", ["b"])]
    result = build_dependency_waves(rules)
    assert [r[0]["rule_id"] for r in result["waves"]] == ["a", "b", "c"]


def test_diamond_dependency_collapses_at_root_and_leaf():
    rules = [
        _rule("root"),
        _rule("left", ["root"]),
        _rule("right", ["root"]),
        _rule("leaf", ["left", "right"]),
    ]
    result = build_dependency_waves(rules)
    assert len(result["waves"]) == 3
    assert {r["rule_id"] for r in result["waves"][1]} == {"left", "right"}
    assert result["waves"][2][0]["rule_id"] == "leaf"


def test_cycle_raises():
    rules = [_rule("a", ["b"]), _rule("b", ["a"])]
    with pytest.raises(DependencyCycleError):
        build_dependency_waves(rules)


def test_external_deps_surfaced_not_blocking():
    rules = [_rule("a", ["external_x"])]
    result = build_dependency_waves(rules)
    assert "external_x" in result["external_deps"]
    assert len(result["waves"]) == 1


def test_comma_string_depends_on_is_tolerated():
    rules = [_rule("a"), {"rule_id": "b", "depends_on": "a, , a"}]
    result = build_dependency_waves(rules)
    assert len(result["waves"]) == 2
    assert result["waves"][1][0]["rule_id"] == "b"


def test_skip_downstream_when_upstream_fails():
    rules = [
        _rule("a"),
        _rule("b", ["a"]),
        _rule("c", ["b"]),
        _rule("d"),
    ]
    waves = build_dependency_waves(rules)["waves"]
    remaining, skipped = filter_skipped_by_failed_upstream(waves, failed_rule_ids={"a"})
    skipped_ids = {r["rule_id"] for r in skipped}
    assert {"b", "c"} <= skipped_ids
    remaining_ids = {r["rule_id"] for wave in remaining for r in wave}
    assert "d" in remaining_ids
    assert "a" not in remaining_ids
