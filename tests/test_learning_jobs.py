from trustgrid.domain.learning.jobs import build_daily_improvement_plan
import trustgrid.domain.learning.jobs as jobs


def test_build_daily_improvement_plan_creates_recommendations(monkeypatch):
    monkeypatch.setattr(jobs, 'refresh_learning_state', lambda *args, **kwargs: [
        {'instance_id': 'i1', 'suggested_action': 'tune_threshold', 'rule_name': 'Freshness', 'rationale': 'drift', 'drift_score': 0.8, 'latest_failure_rate': 0.1, 'table_fqn': 'a.b.c', 'column_name': '', 'auto_tuned_thresholds': {}}
    ])
    created = []
    monkeypatch.setattr(jobs, 'create_recommendation', lambda rec, token, warehouse_id='': created.append(rec) or 'rec-1')
    result = build_daily_improvement_plan('tok', 'wh')
    assert result['recommendations_created'] == 1
    assert len(created) == 1
