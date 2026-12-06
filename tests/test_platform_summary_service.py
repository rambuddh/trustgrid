from trustgrid.services import platform_summary_service as pss


def test_control_tower_snapshot_aggregates(monkeypatch):
    monkeypatch.setattr(pss, 'build_autonomy_control_tower', lambda *a, **k: {
        'policy': type('P', (), {'mode': 'recommend'})(),
        'incidents': {'open': 2, 'rows': [{'table_fqn': 'a', 'severity': 'critical'}]},
        'recommendations': {'open': 3},
        'learning': [{'drift_score': 0.5}],
        'recommended_actions': ['Do thing'],
    })
    class FakeDF:
        def __init__(self, rows):
            self._rows = rows
            self.empty = len(rows) == 0
            self.iloc = [rows[0]] if rows else []
        def iterrows(self):
            for i, r in enumerate(self._rows):
                yield i, r
        def fillna(self, _):
            return self
        def to_dict(self, orient='records'):
            return self._rows
    monkeypatch.setattr(pss, '_safe_qry', lambda sql, *a, **k: FakeDF([{'failure_rows': 7}]) if 'COUNT(*) AS failure_rows' in sql else FakeDF([]))
    monkeypatch.setattr(pss, 'get_subsystem_health_snapshot', lambda *a, **k: [{'subsystem': 'ai', 'status': 'ok'}])
    monkeypatch.setattr(pss, 'list_recommendations', lambda *a, **k: [{'title': 'Tune threshold'}])
    snap = pss.get_control_tower_snapshot('t')
    assert snap['kpis']['open_incidents'] == 2
    assert snap['kpis']['open_recommendations'] == 3
    assert snap['kpis']['failed_rows'] == 7
    assert snap['subsystem_health'][0]['subsystem'] == 'ai'


def test_explorer_snapshot_filters(monkeypatch):
    class FakeDF:
        def __init__(self, rows):
            self._rows = rows
            self.empty = len(rows) == 0
        def fillna(self, _):
            return self
        def iterrows(self):
            for i, r in enumerate(self._rows):
                yield i, r
    # get_explorer_snapshot queries information_schema and returns catalog_name, schema_name, table_name
    registry_rows = [
        {'catalog_name': 'main', 'schema_name': 'gold', 'table_name': 'customers'},
        {'catalog_name': 'main', 'schema_name': 'silver', 'table_name': 'orders'},
    ]
    from trustgrid.services import platform_summary_service as pss_mod
    monkeypatch.setattr(pss_mod, 'qry', lambda sql, *a, **k: FakeDF(registry_rows))
    rows = pss.get_explorer_snapshot('t', search='customers', layer='gold')
    assert len(rows) == 1
    assert rows[0]['table_fqn'] == 'main.gold.customers'
