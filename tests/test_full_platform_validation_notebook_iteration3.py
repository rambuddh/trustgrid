from trustgrid import qa_full_platform_validation_notebook as nb


def test_run_includes_iteration3_checks(monkeypatch):
    monkeypatch.setattr(nb, 'get_control_tower_snapshot', lambda *a, **k: {'kpis': {'open_incidents': 1}, 'incidents_by_table': []})
    monkeypatch.setattr(nb, 'get_explorer_snapshot', lambda *a, **k: [])
    monkeypatch.setattr(nb, 'get_rule_studio_snapshot', lambda *a, **k: {'counts': {'templates': 2}})
    monkeypatch.setattr(nb, 'get_automation_center_snapshot', lambda *a, **k: {'decision_rows': []})
    monkeypatch.setattr(nb, 'build_autonomy_control_tower', lambda *a, **k: {'recommended_actions': ['triage']})
    monkeypatch.setattr(nb, 'build_daily_improvement_plan', lambda *a, **k: {'recommendations_created': 1})
    monkeypatch.setattr(nb, 'list_recommendations', lambda *a, **k: [{'recommendation_id': 'r1'}])
    monkeypatch.setattr(nb, 'build_operator_brief', lambda **kwargs: {'result': {'ok': True}})
    monkeypatch.setattr(nb, 'list_decision_queue', lambda *a, **k: [])
    monkeypatch.setattr(nb, 'execute_approved_decisions', lambda *a, **k: [])
    result = nb.run(token='tok', warehouse_id='wh')
    names = {c['name'] for c in result['checks']}
    assert 'operator_brief_task' in names
    assert 'decision_queue_snapshot' in names
    assert 'execute_approved_decisions' in names
