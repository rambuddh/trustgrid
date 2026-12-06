from trustgrid.ai.tasks import AITaskSpec, build_rule_pack_task, run_ai_task
import trustgrid.ai.tasks as tasks


def test_run_ai_task_parses_json(monkeypatch):
    monkeypatch.setattr(tasks, 'call_ai_text', lambda req: '{"summary":"ok","confidence_score":0.8}')
    result = run_ai_task(AITaskSpec(task_name='demo', prompt='hello'))
    assert result.ok is True
    assert result.parsed['summary'] == 'ok'
    assert result.confidence_score == 0.8


def test_build_rule_pack_task_names_task():
    spec = build_rule_pack_task(table_fqn='main.gold.customers', profile_summary='columns: id, email')
    assert spec.task_name == 'propose_rule_pack'
    assert 'main.gold.customers' in spec.prompt


from trustgrid.ai.tasks import build_threshold_tuning_task, build_mapping_suggestion_task


def test_build_threshold_and_mapping_tasks():
    spec1 = build_threshold_tuning_task(table_fqn="main.gold.customers", rule_name="freshness", metrics_summary="fail_rate=0.1")
    spec2 = build_mapping_suggestion_task(table_fqn="main.gold.customers", columns=["id", "email"], candidate_templates=["not_null", "unique"])
    assert spec1.task_name == "recommend_threshold_tuning"
    assert spec2.task_name == "suggest_rule_mappings"
