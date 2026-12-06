from trustgrid.domain.autonomy import service as svc


def test_queue_recommendation_actions_filters_by_confidence(monkeypatch):
    monkeypatch.setattr(svc, 'list_recommendations', lambda *a, **k: [
        {'recommendation_id': 'r1', 'confidence_score': 0.95, 'recommendation_type': 'promote_rule', 'title': 'Promote rule'},
        {'recommendation_id': 'r2', 'confidence_score': 0.5, 'recommendation_type': 'tune_threshold', 'title': 'Tune threshold'},
    ])
    monkeypatch.setattr(svc, '_queue_open_decision', lambda row, **kwargs: f"d-{row['recommendation_id']}")
    monkeypatch.setattr(svc, 'upsert_subsystem_health', lambda **kwargs: None)
    queued = svc.queue_recommendation_actions('tok', 'wh', mode='recommend', limit=10)
    assert queued == [{'decision_id': 'd-r1', 'recommendation_id': 'r1', 'recommended_action': 'promote_rule', 'confidence_score': 0.95}]


def test_execute_approved_decisions_dispatches_and_applies(monkeypatch):
    monkeypatch.setattr(svc, 'list_decision_queue', lambda *a, **k: [{'decision_id': 'd1', 'evidence': {'recommendation_id': 'r1'}, 'entity_key': 'r1', 'recommended_action': 'promote_rule'}])
    transitions = []
    monkeypatch.setattr(svc, 'transition_recommendation_status', lambda recommendation_id, new_status, **kwargs: transitions.append((recommendation_id, new_status)) or (True, 'ok'))
    monkeypatch.setattr(svc, 'dispatch_decision_channels', lambda decision, **kwargs: [{'channel': 'internal', 'status': 'queued'}])
    monkeypatch.setattr(svc, 'qry_exec', lambda *a, **k: None)
    results = svc.execute_approved_decisions('tok', 'wh', mode='recommend')
    assert len(results) == 1
    assert transitions == [('r1', 'in_progress'), ('r1', 'applied')]
