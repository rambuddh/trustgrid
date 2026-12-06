from trustgrid.services import ai_task_service as svc
from trustgrid.ai.tasks import AITaskResult


def test_build_task_known_builder():
    spec = svc.build_task('propose_rule_pack', table_fqn='main.gold.customers', profile_summary='id,email')
    assert spec.task_name == 'propose_rule_pack'
    assert 'main.gold.customers' in spec.prompt


def test_execute_task_records_ai_event(monkeypatch):
    monkeypatch.setattr(svc, 'run_ai_task', lambda spec: AITaskResult(task_name=spec.task_name, ok=True, raw_text='{}', parsed={'summary': 'ok'}, confidence_score=0.9))
    calls = {'events': 0, 'health': 0}
    monkeypatch.setattr(svc, 'record_event', lambda **kwargs: calls.__setitem__('events', calls['events'] + 1))
    monkeypatch.setattr(svc, 'upsert_subsystem_health', lambda **kwargs: calls.__setitem__('health', calls['health'] + 1))
    result = svc.execute_task('propose_rule_pack', table_fqn='main.gold.customers', profile_summary='id,email', token='tok')
    assert result.ok is True
    assert calls['events'] == 1
    assert calls['health'] == 1
