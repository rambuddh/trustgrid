from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ..tg_validation import validate_sql_logic, normalize_rule_params
from ..tg_db import qry, qry_exec
from ..tg_config import BASE_RULES_TABLE
from ..rules.repository import (
    create_rule_instance as create_framework_rule_instance,
    create_rule_template as create_framework_rule_template,
    list_rule_instances,
    list_rule_templates,
    list_rules as list_legacy_rules,
    list_mappings as list_legacy_mappings,
)
from ..tg_rules import br_create, map_create, derive_logic_sql


from ..tg_config import DynamicTableRef
RULE_VERSIONS_TABLE = DynamicTableRef("qa_rule_versions")



def list_rules(token: str, warehouse_id: str = "", prefer_canonical: bool = True, **filters):
    if prefer_canonical:
        return list_rule_templates(
            token,
            warehouse_id,
            status=filters.get("status", ""),
            domain=filters.get("domain", ""),
            layer=filters.get("layer", ""),
            search=filters.get("search", ""),
        )
    return list_legacy_rules(
        token,
        search=filters.get("search"),
        rule_type=filters.get("rule_type"),
        severity=filters.get("severity"),
        category=filters.get("category"),
    )


def list_instances(token: str, warehouse_id: str = "", **filters):
    return list_rule_instances(
        token,
        warehouse_id,
        table_fqn=filters.get("table_fqn", ""),
        template_id=filters.get("template_id", ""),
        status=filters.get("status", ""),
        limit=int(filters.get("limit", 500) or 500),
    )


def create_rule_definition(payload: dict[str, Any], token: str, warehouse_id: str = ""):
    params = normalize_rule_params(payload.get("category") or payload.get("rule_type"), payload.get("parameters") or payload, payload.get("rule_expression"))
    create_payload = dict(payload)
    create_payload["parameters"] = params
    if not create_payload.get("logic_sql"):
        create_payload["logic_sql"] = derive_logic_sql({**create_payload, 'parameters': params})
    if not create_payload.get("rule_expression"):
        create_payload["rule_expression"] = create_payload["logic_sql"]
    errors = validate_sql_logic(create_payload.get("logic_sql", ""), token=token, warehouse_id=warehouse_id)
    if errors:
        return False, errors
    template_id = create_framework_rule_template(create_payload, token, warehouse_id)
    legacy_ok, legacy_msg = br_create(create_payload, token)
    return True, {"template_id": template_id, "legacy_result": {"ok": legacy_ok, "message": legacy_msg}}


def create_rule_version(rule_id: str, version_payload: dict[str, Any], token: str):
    from ..tg_rules import br_next_version_num
    version_num = br_next_version_num(rule_id, token)
    now = datetime.utcnow().isoformat()

    sql = f"""
    INSERT INTO {RULE_VERSIONS_TABLE}
      (version_id, rule_id, version_num, status, sql_expression, pyspark_expression,
       parameters_json, rationale, created_at, created_by)
    VALUES
      (uuid(), '{rule_id}', {version_num}, 'draft',
       '{_safe(version_payload.get("sql_expression", ""))}',
       '{_safe(version_payload.get("pyspark_expression", ""))}',
       '{_safe(json.dumps(version_payload.get("parameters", {})))}',
       '{_safe(version_payload.get("rationale", ""))}',
       '{now}', 'app_user')
    """
    ok = qry_exec(sql, token)
    return ok, version_num


def publish_rule_version(rule_id: str, version_num: int, token: str):
    now = datetime.utcnow().isoformat()
    sql = f"""
    UPDATE {RULE_VERSIONS_TABLE}
    SET status='published'
    WHERE rule_id='{_safe(rule_id)}' AND version_num={int(version_num)}
    """
    ok = qry_exec(sql, token)
    if not ok:
        return False

    qry_exec(
        f"""
        UPDATE {BASE_RULES_TABLE}
        SET version={int(version_num)}, updated_at='{now}'
        WHERE rule_id='{_safe(rule_id)}'
        """,
        token,
    )
    return True


def list_rule_versions(rule_id: str, token: str):
    return qry(
        f"""
        SELECT rule_id, version_num, status, sql_expression, pyspark_expression,
               parameters_json, rationale, created_at, created_by
        FROM {RULE_VERSIONS_TABLE}
        WHERE rule_id='{_safe(rule_id)}'
        ORDER BY version_num DESC
        """,
        token,
    )


def create_mapping(mapping_payload: dict[str, Any], token: str, warehouse_id: str = ""):
    template_id = str(mapping_payload.get("template_id") or "").strip()
    if not template_id:
        source_rule_name = str(mapping_payload.get("rule_name") or mapping_payload.get("rule_id") or "Mapped Rule")
        template_id = create_framework_rule_template({
            "name": source_rule_name,
            "rule_name": source_rule_name,
            "rule_type": mapping_payload.get("rule_type") or mapping_payload.get("category") or "custom_sql",
            "rule_description": mapping_payload.get("rule_description") or "Legacy mapping template",
            "parameters": mapping_payload.get("parameters") or {},
            "status": "published",
            "source": "mapping_bridge",
        }, token, warehouse_id)
    instance_id = create_framework_rule_instance(mapping_payload, template_id=template_id, token=token, warehouse_id=warehouse_id)
    legacy_ok, legacy_msg = map_create(mapping_payload, token)
    return True, {"instance_id": instance_id, "legacy_result": {"ok": legacy_ok, "message": legacy_msg}}


def list_mappings(token: str, warehouse_id: str = "", prefer_canonical: bool = True):
    if prefer_canonical:
        return list_rule_instances(token, warehouse_id)
    return list_legacy_mappings(token)


def _safe(v: str) -> str:
    return str(v or "").replace("'", "''")
