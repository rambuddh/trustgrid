from trustgrid.services.migration_service import normalize_legacy_mapping, normalize_legacy_rule


def test_normalize_legacy_rule_builds_template_model():
    model = normalize_legacy_rule(
        {
            "rule_name": "Null check",
            "rule_type": "not_null",
            "description": "No nulls allowed",
            "parameters": {"threshold": 0},
            "status": "published",
        }
    )
    assert model.name == "Null check"
    assert model.rule_type == "not_null"
    assert model.parameters["threshold"] == 0
    assert model.source == "legacy_rule_migration"


def test_normalize_legacy_mapping_builds_fqn_from_parts():
    instance = normalize_legacy_mapping(
        {
            "catalog_name": "main",
            "schema_name": "gold",
            "table_name": "customers",
            "column_name": "customer_id",
            "mapping_id": "map-1",
            "rule_id": "rule-1",
        },
        template_id="tmpl-1",
    )
    assert instance.table_fqn == "main.gold.customers"
    assert instance.template_id == "tmpl-1"
    assert instance.source_mapping_id == "map-1"
