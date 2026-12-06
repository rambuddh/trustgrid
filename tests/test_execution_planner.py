from trustgrid.execution.planner import build_execution_plan, collect_targets


def test_collect_targets_deduplicates_and_preserves_scope_types():
    request = {
        "selected_table_fqns": ["cat.sch.tbl", "cat.sch.tbl", "cat.sch.tbl2"],
        "selected_mapping_ids": ["m1"],
        "selected_rule_ids": ["r1", "r1"],
        "selected_instance_ids": ["i1"],
    }
    targets = collect_targets(request)
    identities = [t.scope_identity() for t in targets]
    assert len(identities) == len(set(identities))
    assert any(t.table_fqn == "cat.sch.tbl" for t in targets)
    assert any(t.mapping_id == "m1" for t in targets)
    assert any(t.rule_id == "r1" for t in targets)
    assert any(t.instance_id == "i1" for t in targets)


def test_build_execution_plan_includes_instance_scope_in_metadata():
    plan = build_execution_plan(
        {
            "run_mode": "hybrid",
            "execution_mode": "workflow_job",
            "selected_table_fqns": ["a.b.c"],
            "selected_instance_ids": ["inst-1", "inst-2"],
        }
    )
    assert plan.run_mode == "hybrid"
    assert plan.execution_mode == "workflow_job"
    assert plan.metadata["selected_instance_count"] == 2
    assert "workflow_job" in plan.scope_key
