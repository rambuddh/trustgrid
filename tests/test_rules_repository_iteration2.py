from trustgrid.rules import repository as repo


class _DF(list):
    @property
    def empty(self):
        return len(self) == 0

    def fillna(self, *_args, **_kwargs):
        return self

    def iterrows(self):
        for i, row in enumerate(self):
            yield i, _Row(row)


class _Row(dict):
    def to_dict(self):
        return dict(self)


def test_create_rule_template_delegates_to_framework_upsert(monkeypatch):
    seen = {}
    monkeypatch.setattr(repo, 'upsert_rule_template', lambda **kwargs: seen.update(kwargs) or 'tmpl-1')
    template_id = repo.create_rule_template({
        'rule_name': 'Null check',
        'rule_type': 'not_null',
        'rule_description': 'No nulls',
        'parameters': {'threshold': 0},
        'status': 'published',
    }, 'tok', 'wh')
    assert template_id == 'tmpl-1'
    assert seen['name'] == 'Null check'
    assert seen['rule_type'] == 'not_null'
    assert seen['status'] == 'published'


def test_list_rule_instances_reconstructs_table_fqn_and_thresholds(monkeypatch):
    monkeypatch.setattr(repo, 'ensure_phase1_tables', lambda *_args, **_kwargs: None)
    monkeypatch.setattr(repo, 'qry', lambda *args, **kwargs: _DF([
        {
            'instance_id': 'inst-1',
            'catalog_name': 'main',
            'schema_name': 'gold',
            'table_name': 'customers',
            'thresholds_json': '{"max_failure_rate": 0.02}',
            'column_name': 'customer_id',
            'status': 'active',
        }
    ]))
    rows = repo.list_rule_instances('tok', 'wh')
    assert rows[0]['table_fqn'] == 'main.gold.customers'
    assert rows[0]['thresholds']['max_failure_rate'] == 0.02
