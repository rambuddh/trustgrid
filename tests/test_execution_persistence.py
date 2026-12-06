from trustgrid.execution import persistence as p


def test_persist_run_outcome_to_framework_writes_runs_failures_and_learning(monkeypatch):
    calls = {"runs": [], "failures": [], "learning": []}

    monkeypatch.setattr(p, "record_rule_run", lambda **kwargs: calls["runs"].append(kwargs) or {"rule_run_id": "rr-1", "instance_id": kwargs["instance_id"]})
    monkeypatch.setattr(p, "record_rule_failures", lambda **kwargs: calls["failures"].append(kwargs) or ["f-1"])
    monkeypatch.setattr(p, "update_learning_state_from_run", lambda *args, **kwargs: calls["learning"].append((args, kwargs)) or None)

    persisted = p.persist_run_outcome_to_framework(
        run_result={
            "run_id": "run-1",
            "execution_mode": "sql_warehouse",
            "details": [
                {
                    "instance_id": "inst-1",
                    "status": "failed",
                    "failure_count": 2,
                    "evaluated_count": 10,
                    "table_fqn": "main.gold.customers",
                    "failed_records": [{"id": 1, "failure_reason": "null id"}],
                }
            ],
        },
        token="tok",
        warehouse_id="wh",
    )
    assert persisted == [{"instance_id": "inst-1", "rule_run_id": "rr-1"}]
    assert len(calls["runs"]) == 1
    assert len(calls["failures"]) == 1
    assert len(calls["learning"]) == 1
