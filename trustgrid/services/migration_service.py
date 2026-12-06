from __future__ import annotations

from typing import Any

from trustgrid.tg_db import qry
from trustgrid.tg_rules import br_list, map_list
from trustgrid.domain.models import RuleInstanceModel, RuleTemplateModel
from trustgrid.services.framework_registry_service import ensure_learning_state, upsert_rule_instance, upsert_rule_template


def normalize_legacy_rule(row: dict[str, Any]) -> RuleTemplateModel:
    params = row.get("parameters") or row.get("parameters_json") or {}
    if isinstance(params, str):
        params = {"raw_parameters": params}
    return RuleTemplateModel(
        name=str(row.get("rule_name") or row.get("name") or "legacy_rule"),
        rule_type=str(row.get("rule_type") or row.get("category") or "custom_sql"),
        description=str(row.get("description") or row.get("rationale") or ""),
        parameters=dict(params),
        ai_generated=False,
        confidence_score=float(row.get("confidence_score") or 1.0),
        domain=str(row.get("domain") or "legacy"),
        layer=str(row.get("layer") or ""),
        status=str(row.get("status") or "published"),
        source="legacy_rule_migration",
    )


def normalize_legacy_mapping(row: dict[str, Any], *, template_id: str) -> RuleInstanceModel:
    table_fqn = str(row.get("table_fqn") or "").strip()
    if not table_fqn:
        catalog = str(row.get("catalog_name") or "").strip()
        schema = str(row.get("schema_name") or "").strip()
        table = str(row.get("table_name") or "").strip()
        table_fqn = ".".join([p for p in [catalog, schema, table] if p])
    return RuleInstanceModel(
        template_id=template_id,
        table_fqn=table_fqn,
        column_name=str(row.get("column_name") or ""),
        status=str(row.get("status") or "draft"),
        thresholds=row.get("thresholds") or row.get("parameters") or {},
        source_rule_id=str(row.get("rule_id") or ""),
        source_mapping_id=str(row.get("mapping_id") or ""),
    )


def migrate_legacy_rules_to_framework(token: str, warehouse_id: str = "", limit: int = 0) -> dict[str, Any]:
    rules_df = br_list(token)
    mappings_df = map_list(token)
    if rules_df is None or getattr(rules_df, 'empty', True):
        return {"templates": 0, "instances": 0}

    rules = rules_df.fillna("").to_dict(orient="records")
    mappings = [] if mappings_df is None or getattr(mappings_df, 'empty', True) else mappings_df.fillna("").to_dict(orient="records")
    if limit and limit > 0:
        rules = rules[:limit]

    template_ids_by_rule: dict[str, str] = {}
    template_count = 0
    instance_count = 0
    for row in rules:
        model = normalize_legacy_rule(row)
        template_id = upsert_rule_template(token=token, warehouse_id=warehouse_id, **model.to_dict())
        template_count += 1
        template_ids_by_rule[str(row.get("rule_id") or "")] = template_id

    for row in mappings:
        rule_id = str(row.get("rule_id") or "")
        template_id = template_ids_by_rule.get(rule_id)
        if not template_id:
            continue
        instance_model = normalize_legacy_mapping(row, template_id=template_id)
        if not instance_model.table_fqn:
            continue
        instance_id = upsert_rule_instance(token=token, warehouse_id=warehouse_id, **instance_model.to_dict())
        ensure_learning_state(instance_id, token=token, warehouse_id=warehouse_id)
        instance_count += 1

    return {"templates": template_count, "instances": instance_count}
