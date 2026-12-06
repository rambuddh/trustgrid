from trustgrid import qa_full_platform_validation_notebook as nb


def test_validation_notebook_run(monkeypatch):
    monkeypatch.setattr(nb, 'get_control_tower_snapshot', lambda *a, **k: {'kpis': {'open_incidents': 1}})
    monkeypatch.setattr(nb, 'get_explorer_snapshot', lambda *a, **k: [{'table_fqn': 'a'}])
    monkeypatch.setattr(nb, 'get_rule_studio_snapshot', lambda *a, **k: {'counts': {'templates': 4}})
    monkeypatch.setattr(nb, 'get_automation_center_snapshot', lambda *a, **k: {'decision_rows': []})
    monkeypatch.setattr(nb, 'build_autonomy_control_tower', lambda *a, **k: {'recommended_actions': ['x']})
    monkeypatch.setattr(nb, 'build_daily_improvement_plan', lambda *a, **k: {'recommendations_created': 2})
    monkeypatch.setattr(nb, 'list_recommendations', lambda *a, **k: [])
    monkeypatch.setattr(nb, 'build_operator_brief', lambda **kwargs: {'result': {'ok': True}})
    monkeypatch.setattr(nb, 'list_decision_queue', lambda *a, **k: [])
    monkeypatch.setattr(nb, 'execute_approved_decisions', lambda *a, **k: [])
    result = nb.run(token='t')
    assert result['passed'] is True
    assert len(result['checks']) == 9
