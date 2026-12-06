from __future__ import annotations

from unittest.mock import patch

import pandas as pd

from trustgrid.execution.planner import compute_rule_dependency_waves


def test_empty_rule_ids_returns_trivial_plan():
    plan = compute_rule_dependency_waves(token="t", warehouse_id="w", rule_ids=[])
    assert plan["wave_rule_ids"] == []
    assert plan["rule_count"] == 0
    assert plan["cycle"] is None


def test_planner_builds_waves_from_catalog():
    df = pd.DataFrame([
        {"rule_id": "a", "rule_name": "A", "depends_on": []},
        {"rule_id": "b", "rule_name": "B", "depends_on": ["a"]},
    ])
    with patch("trustgrid.tg_rules.br_list", return_value=df):
        plan = compute_rule_dependency_waves(token="t", warehouse_id="w", rule_ids=["a", "b"])
    assert plan["wave_rule_ids"] == [["a"], ["b"]]
    assert plan["cycle"] is None


def test_missing_rules_get_synthesised_as_standalone():
    empty = pd.DataFrame(columns=["rule_id", "rule_name", "depends_on"])
    with patch("trustgrid.tg_rules.br_list", return_value=empty):
        plan = compute_rule_dependency_waves(token="t", warehouse_id="w", rule_ids=["x", "y"])
    # both standalone — single wave
    assert len(plan["wave_rule_ids"]) == 1
    assert set(plan["wave_rule_ids"][0]) == {"x", "y"}


def test_cycle_is_reported_not_raised():
    df = pd.DataFrame([
        {"rule_id": "a", "rule_name": "A", "depends_on": ["b"]},
        {"rule_id": "b", "rule_name": "B", "depends_on": ["a"]},
    ])
    with patch("trustgrid.tg_rules.br_list", return_value=df):
        plan = compute_rule_dependency_waves(token="t", warehouse_id="w", rule_ids=["a", "b"])
    assert plan["cycle"] is not None
    assert plan["wave_rule_ids"] == []
