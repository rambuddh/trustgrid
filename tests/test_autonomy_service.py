from trustgrid.domain.autonomy.service import build_autonomy_control_tower
import trustgrid.domain.autonomy.service as svc


def test_build_autonomy_control_tower_merges_sources(monkeypatch):
    monkeypatch.setattr(svc, 'get_incident_queue_snapshot', lambda *args, **kwargs: {'has_critical': True, 'rows': [{'severity': 'critical'}], 'stats': {'open_incidents': 1}})
    monkeypatch.setattr(svc, 'list_learning_recommendations', lambda *args, **kwargs: [{'suggested_action': 'open_incident'}])
    monkeypatch.setattr(svc, 'summarize_recommendation_queue', lambda *args, **kwargs: {'open': 2})
    monkeypatch.setattr(svc, 'queue_recommendation_actions', lambda *args, **kwargs: [])
    monkeypatch.setattr(svc, 'list_decision_queue', lambda *args, **kwargs: [])
    summary = build_autonomy_control_tower('tok', 'wh', mode='jira_slack')
    assert summary['policy'].auto_jira is True
    assert summary['policy'].auto_slack is True
    assert 'Escalate critical incidents' in summary['recommended_actions']
