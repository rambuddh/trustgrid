from trustgrid.domain.models import RecommendationModel
from trustgrid.services import rule_studio_service as rss


def test_build_rule_pack_recommendations_normalizes_templates():
    parsed = {
        'rule_pack_name': 'Customer Quality Pack',
        'summary': 'Recommended controls for customer table.',
        'confidence_score': 0.82,
        'templates': [
            {
                'name': 'Customer ID unique',
                'rule_type': 'uniqueness',
                'description': 'Ensure customer_id is unique.',
                'parameters': {'column': 'customer_id'},
                'applicability': {'column_name': 'customer_id', 'domain': 'customer'},
            },
            'ignore-me',
        ],
    }

    rows = rss.build_rule_pack_recommendations(parsed, table_fqn='main.gold.customers', layer='gold')
    assert len(rows) == 1
    first = rows[0]
    assert isinstance(first, RecommendationModel)
    assert first.recommendation_type == 'promote_rule_pack'
    assert first.entity_key == 'main.gold.customers'
    assert first.proposed_payload['template_name'] == 'Customer ID unique'
    assert first.proposed_payload['column_name'] == 'customer_id'
    assert first.evidence['rule_pack_name'] == 'Customer Quality Pack'


def test_persist_rule_pack_recommendations_creates_recommendations(monkeypatch):
    created = []
    monkeypatch.setattr(rss, 'create_recommendation', lambda recommendation, **kwargs: created.append(recommendation.title) or f"rec-{len(created)}")

    parsed = {
        'rule_pack_name': 'Pack',
        'templates': [
            {'name': 'Null check', 'rule_type': 'null_check', 'parameters': {'column': 'email'}},
            {'name': 'Unique check', 'rule_type': 'uniqueness', 'parameters': {'column': 'id'}},
        ],
    }

    ids = rss.persist_rule_pack_recommendations(parsed, table_fqn='main.gold.customers', token='tok', warehouse_id='wh', layer='gold')
    assert ids == ['rec-1', 'rec-2']
    assert created == ['Null check', 'Unique check']


def test_promote_open_rule_pack_recommendations_materializes_templates_and_instances(monkeypatch):
    monkeypatch.setattr(rss, 'list_recommendations', lambda *args, **kwargs: [
        {
            'recommendation_id': 'rec-1',
            'recommendation_type': 'promote_rule_pack',
            'entity_key': 'main.gold.customers',
            'title': 'Unique customer id',
            'summary': 'Promote unique rule',
            'confidence_score': 0.9,
            'proposed_payload': {
                'table_fqn': 'main.gold.customers',
                'template_name': 'Unique customer id',
                'rule_type': 'uniqueness',
                'description': 'Ensure customer_id is unique.',
                'parameters': {'column': 'customer_id'},
                'column_name': 'customer_id',
                'layer': 'gold',
                'applicability': {'domain': 'customer'},
            },
        },
        {
            'recommendation_id': 'rec-2',
            'recommendation_type': 'other',
            'entity_key': 'main.gold.customers',
        },
    ])
    template_calls = []
    instance_calls = []
    transitions = []
    monkeypatch.setattr(rss, 'upsert_rule_template', lambda **kwargs: template_calls.append(kwargs) or 'tpl-1')
    monkeypatch.setattr(rss, 'upsert_rule_instance', lambda **kwargs: instance_calls.append(kwargs) or 'inst-1')
    monkeypatch.setattr(rss, 'transition_recommendation_status', lambda recommendation_id, new_status, **kwargs: transitions.append((recommendation_id, new_status)) or (True, 'ok'))

    promoted = rss.promote_open_rule_pack_recommendations('main.gold.customers', token='tok', warehouse_id='wh')

    assert promoted == [{'recommendation_id': 'rec-1', 'template_id': 'tpl-1', 'instance_id': 'inst-1', 'title': 'Unique customer id'}]
    assert template_calls[0]['status'] == 'approved'
    assert instance_calls[0]['status'] == 'approved'
    assert transitions == [('rec-1', 'approved')]
