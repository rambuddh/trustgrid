from trustgrid.services import integration_delivery_service as ids


def test_dispatch_decision_channels_records_outputs(monkeypatch):
    recorded = []
    monkeypatch.setattr(ids, 'record_delivery_attempt', lambda **kwargs: recorded.append(kwargs) or 'evt-1')
    deliveries = ids.dispatch_decision_channels({'decision_id': 'dec-1', 'entity_key': 'tbl', 'recommended_action': 'open_incident'}, auto_jira=True, auto_slack=True, token='tok')
    assert len(deliveries) == 2
    assert {d['channel'] for d in deliveries} == {'jira', 'slack'}
    assert len(recorded) == 2
