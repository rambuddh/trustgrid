from __future__ import annotations

import json
from typing import Any

from trustgrid.tg_db import qry, sql_quote
from trustgrid.tg_rules import br_list as legacy_br_list, map_list as legacy_map_list, br_versions, br_next_version_num
from trustgrid.tg_config import RULE_INSTANCES_TABLE, RULE_TEMPLATES_TABLE
from trustgrid.domain.models import RuleInstanceModel, RuleTemplateModel
from trustgrid.services.framework_registry_service import ensure_phase1_tables, upsert_rule_instance, upsert_rule_template
from trustgrid.services.migration_service import migrate_legacy_rules_to_framework


def _decode_json(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    text = str(value or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        return text


def list_rule_templates(
    token: str,
    warehouse_id: str = "",
    *,
    status: str = "",
    domain: str = "",
    layer: str = "",
    search: str = "",
    limit: int = 200,
) -> list[dict[str, Any]]:
    ensure_phase1_tables(token, warehouse_id)
    where: list[str] = []
    if status:
        where.append(f"status = {sql_quote(status)}")
    if domain:
        where.append(f"domain = {sql_quote(domain)}")
    if layer:
        where.append(f"layer = {sql_quote(layer)}")
    if search:
        q = search.lower().replace("'", "''")
        where.append(f"(LOWER(name) LIKE '%{q}%' OR LOWER(description) LIKE '%{q}%')")
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    df = qry(
        f"SELECT * FROM {RULE_TEMPLATES_TABLE} {where_sql} ORDER BY updated_at DESC LIMIT {int(limit)}",
        token,
        warehouse_id,
        context="list_rule_templates",
        raise_on_error=False,
    )
    if df is None or df.empty:
        return []
    rows = []
    for _, row in df.fillna("").iterrows():
        payload = row.to_dict()
        payload["parameters"] = _decode_json(payload.pop("parameters_json", "{}"))
        rows.append(payload)
    return rows


def list_rule_instances(
    token: str,
    warehouse_id: str = "",
    *,
    table_fqn: str = "",
    template_id: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, Any]]:
    ensure_phase1_tables(token, warehouse_id)
    where: list[str] = []
    if table_fqn:
        parts = str(table_fqn).split(".")
        if len(parts) == 3:
            where.extend([
                f"catalog_name = {sql_quote(parts[0])}",
                f"schema_name = {sql_quote(parts[1])}",
                f"table_name = {sql_quote(parts[2])}",
            ])
    if template_id:
        where.append(f"template_id = {sql_quote(template_id)}")
    if status:
        where.append(f"status = {sql_quote(status)}")
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    df = qry(
        f"SELECT * FROM {RULE_INSTANCES_TABLE} {where_sql} ORDER BY updated_at DESC LIMIT {int(limit)}",
        token,
        warehouse_id,
        context="list_rule_instances",
        raise_on_error=False,
    )
    if df is None or df.empty:
        return []
    rows = []
    for _, row in df.fillna("").iterrows():
        payload = row.to_dict()
        payload["table_fqn"] = ".".join([
            str(payload.get("catalog_name") or ""),
            str(payload.get("schema_name") or ""),
            str(payload.get("table_name") or ""),
        ]).strip(".")
        payload["thresholds"] = _decode_json(payload.pop("thresholds_json", "{}"))
        rows.append(payload)
    return rows


def create_rule_template(payload: dict[str, Any], token: str, warehouse_id: str = "") -> str:
    model = RuleTemplateModel(
        name=str(payload.get("rule_name") or payload.get("name") or "Rule"),
        rule_type=str(payload.get("rule_type") or payload.get("category") or "custom_sql"),
        description=str(payload.get("rule_description") or payload.get("description") or ""),
        parameters=dict(payload.get("parameters") or {}),
        ai_generated=bool(payload.get("ai_generated", payload.get("rule_source") == "ai")),
        confidence_score=float(payload.get("confidence_score") or 0.0),
        domain=str(payload.get("domain") or ""),
        layer=str(payload.get("layer") or ""),
        status=str(payload.get("status") or "draft"),
        source=str(payload.get("source") or payload.get("rule_source") or "platform"),
    )
    return upsert_rule_template(token=token, warehouse_id=warehouse_id, **model.to_dict())


def create_rule_instance(mapping_payload: dict[str, Any], *, template_id: str, token: str, warehouse_id: str = "") -> str:
    table_fqn = str(mapping_payload.get("table_fqn") or "").strip()
    if not table_fqn:
        table_fqn = ".".join([
            str(mapping_payload.get("catalog_name") or "").strip(),
            str(mapping_payload.get("schema_name") or "").strip(),
            str(mapping_payload.get("table_name") or "").strip(),
        ]).strip(".")
    model = RuleInstanceModel(
        template_id=template_id,
        table_fqn=table_fqn,
        column_name=str(mapping_payload.get("column_name") or ""),
        status=str(mapping_payload.get("status") or mapping_payload.get("effective_status") or "draft"),
        thresholds=dict(mapping_payload.get("thresholds") or mapping_payload.get("parameters") or {}),
        source_rule_id=str(mapping_payload.get("rule_id") or ""),
        source_mapping_id=str(mapping_payload.get("mapping_id") or ""),
    )
    return upsert_rule_instance(token=token, warehouse_id=warehouse_id, **model.to_dict())


def sync_legacy_catalog(token: str, warehouse_id: str = "", limit: int = 0) -> dict[str, Any]:
    return migrate_legacy_rules_to_framework(token, warehouse_id, limit=limit)


# Compatibility exports
list_rules = legacy_br_list
list_mappings = legacy_map_list
list_rule_versions = br_versions
next_rule_version = br_next_version_num

__all__ = [
    "create_rule_instance",
    "create_rule_template",
    "list_mappings",
    "list_rule_instances",
    "list_rule_templates",
    "list_rule_versions",
    "list_rules",
    "next_rule_version",
    "sync_legacy_catalog",
]
