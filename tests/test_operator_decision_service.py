from __future__ import annotations

from trustgrid.services.operator_decision_service import (
    OperatorDecision,
    decision_to_dict,
    derive_learning_signals,
)


def _d(kind, rule="", table="") -> dict:
    return {"decision_kind": kind, "rule_name": rule, "table_fqn": table}


def test_dataclass_round_trip_preserves_core_fields():
    d = OperatorDecision(decision_kind="suppress", rule_name="r1", table_fqn="c.s.t", reason="flaky")
    as_dict = decision_to_dict(d)
    assert as_dict["decision_kind"] == "suppress"
    assert as_dict["rule_name"] == "r1"
    assert as_dict["table_fqn"] == "c.s.t"
    assert as_dict["reason"] == "flaky"
    assert as_dict["decision_id"]  # auto-generated
    assert as_dict["created_at"]   # auto-generated


def test_suppress_candidates_require_min_three_hits():
    decisions = [
        _d("suppress", "r1", "c.s.t1"),
        _d("suppress", "r1", "c.s.t1"),
        _d("suppress", "r1", "c.s.t1"),
        _d("suppress", "r2", "c.s.t2"),  # only one — below threshold
        _d("dismiss", "r3", "c.s.t3"),
    ]
    signals = derive_learning_signals(decisions)
    rule_names = [c["rule_name"] for c in signals["suppress_candidates"]]
    assert "r1" in rule_names
    assert "r2" not in rule_names


def test_false_positive_detection():
    decisions = [
        _d("reject_rule", "r1"),
        _d("reject_rule", "r1"),
        _d("reject_rule", "r1"),
        _d("approve_rule", "r1"),
        _d("reject_rule", "r2"),
        _d("approve_rule", "r2"),  # tied — should not appear
    ]
    sigs = derive_learning_signals(decisions)
    fp_names = [x["rule_name"] for x in sigs["false_positive_rules"]]
    assert "r1" in fp_names
    assert "r2" not in fp_names


def test_escalation_hotspots_rank_by_volume():
    decisions = [
        _d("escalate", table="c.s.hot"),
        _d("escalate", table="c.s.hot"),
        _d("escalate", table="c.s.cold"),
    ]
    sigs = derive_learning_signals(decisions)
    assert sigs["escalation_hotspots"][0]["table_fqn"] == "c.s.hot"
    assert sigs["escalation_hotspots"][0]["count"] == 2


def test_tune_candidates_require_min_two_hits():
    decisions = [
        _d("tune_threshold", "r1"),
        _d("tune_threshold", "r1"),
        _d("tune_threshold", "r2"),
    ]
    sigs = derive_learning_signals(decisions)
    names = {c["rule_name"] for c in sigs["tune_candidates"]}
    assert "r1" in names
    assert "r2" not in names


def test_empty_decisions_returns_empty_signals():
    sigs = derive_learning_signals([])
    assert sigs["decision_count"] == 0
    assert sigs["suppress_candidates"] == []
    assert sigs["false_positive_rules"] == []
