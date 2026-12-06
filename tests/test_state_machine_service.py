from trustgrid.services import state_machine_service as sms


def test_transition_recommendation_status_valid(monkeypatch):
    monkeypatch.setattr(sms, '_fetch_current_status', lambda *a, **k: 'open')
    called = {}
    monkeypatch.setattr(sms, 'qry_exec', lambda sql, *a, **k: called.setdefault('sql', sql))
    monkeypatch.setattr(sms, 'record_event', lambda **kwargs: 'evt')
    ok, msg = sms.transition_recommendation_status('rec-1', 'reviewed', token='t')
    assert ok is True
    assert 'open -> reviewed' in msg
    assert 'UPDATE' in called['sql']


def test_apply_recommendation_requires_approved(monkeypatch):
    class DF:
        empty = False
        def __init__(self): self.iloc = [type('Row', (), {'fillna': lambda self, x: self, 'to_dict': lambda self: {'status': 'reviewed'}})()]
    monkeypatch.setattr(sms, 'qry', lambda *a, **k: DF())
    ok, msg = sms.apply_recommendation('rec-1', token='t')
    assert ok is False
    assert 'approved' in msg


def test_transition_incident_status_invalid(monkeypatch):
    monkeypatch.setattr(sms, '_fetch_current_status', lambda *a, **k: 'resolved')
    ok, msg = sms.transition_incident_status('inc-1', 'triaged', token='t')
    assert ok is False
    assert 'Invalid transition' in msg
