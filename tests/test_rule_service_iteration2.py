from trustgrid.services import rule_service as svc


def test_create_rule_definition_returns_canonical_and_legacy_results(monkeypatch):
    monkeypatch.setattr(svc, 'normalize_rule_params', lambda *args, **kwargs: {'threshold': 0})
    monkeypatch.setattr(svc, 'validate_sql_logic', lambda *args, **kwargs: [])
    monkeypatch.setattr(svc, 'derive_logic_sql', lambda *args, **kwargs: 'customer_id IS NULL')
    monkeypatch.setattr(svc, 'create_framework_rule_template', lambda payload, token, warehouse_id='': 'tmpl-123')
    monkeypatch.setattr(svc, 'br_create', lambda payload, token: (True, 'legacy created'))

    ok, payload = svc.create_rule_definition({
        'rule_name': 'Null customer id',
        'rule_type': 'not_null',
        'category': 'not_null',
    }, 'tok', 'wh')
    assert ok is True
    assert payload['template_id'] == 'tmpl-123'
    assert payload['legacy_result']['ok'] is True


def test_create_mapping_creates_canonical_instance_and_legacy_mapping(monkeypatch):
    monkeypatch.setattr(svc, 'create_framework_rule_template', lambda *args, **kwargs: 'tmpl-1')
    monkeypatch.setattr(svc, 'create_framework_rule_instance', lambda *args, **kwargs: 'inst-9')
    monkeypatch.setattr(svc, 'map_create', lambda payload, token: (True, 'legacy mapped'))
    ok, payload = svc.create_mapping({
        'catalog_name': 'main',
        'schema_name': 'gold',
        'table_name': 'customers',
        'column_name': 'customer_id',
        'rule_name': 'Null check',
        'rule_type': 'not_null',
    }, 'tok', 'wh')
    assert ok is True
    assert payload['instance_id'] == 'inst-9'
    assert payload['legacy_result']['ok'] is True
