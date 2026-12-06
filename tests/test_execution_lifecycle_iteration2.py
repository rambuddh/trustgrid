from trustgrid.execution import lifecycle


def test_build_canonical_execution_bundle_enriches_plan(monkeypatch):
    monkeypatch.setattr(lifecycle, 'sync_legacy_catalog', lambda *args, **kwargs: {'templates': 2, 'instances': 3})
    monkeypatch.setattr(lifecycle, 'build_execution_plan', lambda request: type('Plan', (), {
        'targets': [type('Target', (), {'table_fqn': 'main.gold.orders', 'instance_id': '', 'column_name': '', 'scope_identity': lambda self: 'x'})()],
        'metadata': {'selected_table_count': 1},
        'to_dict': lambda self: {'scope_key': 'scope-1', 'metadata': self.metadata},
    })())
    monkeypatch.setattr(lifecycle, 'list_rule_instances', lambda *args, **kwargs: [
        {'instance_id': 'inst-1', 'table_fqn': 'main.gold.orders', 'column_name': 'order_id'}
    ])
    monkeypatch.setattr(lifecycle, 'discover_fk_candidates', lambda *args, **kwargs: [
        {'source_table': 'main.gold.orders', 'ref_table': 'main.gold.customers'}
    ])
    bundle = lifecycle.build_canonical_execution_bundle({'selected_table_fqns': ['main.gold.orders']}, token='tok', warehouse_id='wh')
    assert bundle['plan']['metadata']['resolved_instance_count'] == 1
    assert bundle['plan']['metadata']['cross_table_edge_count'] == 1
    assert 'main.gold.customers' in bundle['linked_tables']
