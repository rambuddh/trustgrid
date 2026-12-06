from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from trustgrid.tg_config import (
    ENTITY_RELATIONSHIPS_TABLE,
    RULE_FAILURES_TABLE,
    RULE_INSTANCES_TABLE,
    RULE_LEARNING_STATE_TABLE,
    RULE_RUNS_TABLE,
    RULE_TEMPLATES_TABLE,
)
from trustgrid.tg_db import json_sql, qry, qry_exec, safe_fqn, sql_bool, sql_float, sql_int, sql_quote


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _split_fqn(table_fqn: str) -> tuple[str, str, str]:
    clean = safe_fqn(table_fqn)
    catalog, schema, table = clean.split(".")
    return catalog, schema, table


def _stable_key(*parts: Any) -> str:
    payload = "||".join(str(p or "").strip() for p in parts)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def ensure_phase1_tables(token: str, warehouse_id: str = "") -> None:
    ddls = {
        "rule_templates": f"""
            CREATE TABLE IF NOT EXISTS {RULE_TEMPLATES_TABLE} (
                template_id STRING NOT NULL,
                template_key STRING,
                name STRING,
                rule_type STRING,
                description STRING,
                parameters_json STRING,
                ai_generated BOOLEAN,
                confidence_score DOUBLE,
                domain STRING,
                layer STRING,
                status STRING,
                source STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        "rule_instances": f"""
            CREATE TABLE IF NOT EXISTS {RULE_INSTANCES_TABLE} (
                instance_id STRING NOT NULL,
                instance_key STRING,
                template_id STRING,
                catalog_name STRING,
                schema_name STRING,
                table_name STRING,
                column_name STRING,
                status STRING,
                thresholds_json STRING,
                source_rule_id STRING,
                source_mapping_id STRING,
                created_at STRING,
                updated_at STRING,
                last_approved_by STRING,
                last_approved_at STRING
            ) USING DELTA
        """,
        "rule_runs": f"""
            CREATE TABLE IF NOT EXISTS {RULE_RUNS_TABLE} (
                rule_run_id STRING NOT NULL,
                run_id STRING,
                instance_id STRING,
                run_timestamp STRING,
                delta_version BIGINT,
                status STRING,
                failed_count BIGINT,
                total_count BIGINT,
                table_fqn STRING,
                column_name STRING,
                source_rule_id STRING,
                source_mapping_id STRING,
                query_text STRING,
                compute_mode STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
        "rule_failures": f"""
            CREATE TABLE IF NOT EXISTS {RULE_FAILURES_TABLE} (
                failure_id STRING NOT NULL,
                run_id STRING,
                rule_run_id STRING,
                instance_id STRING,
                primary_keys_json STRING,
                failure_reason STRING,
                snapshot_json STRING,
                table_fqn STRING,
                column_name STRING,
                source_rule_id STRING,
                source_mapping_id STRING,
                created_at STRING
            ) USING DELTA
        """,
        "rule_learning_state": f"""
            CREATE TABLE IF NOT EXISTS {RULE_LEARNING_STATE_TABLE} (
                instance_id STRING NOT NULL,
                baseline_metrics_json STRING,
                drift_score DOUBLE,
                noise_score DOUBLE,
                last_updated STRING,
                auto_tuned_thresholds_json STRING,
                last_run_status STRING,
                last_failure_rate DOUBLE,
                run_count BIGINT,
                failure_events BIGINT
            ) USING DELTA
        """,
        "entity_relationships": f"""
            CREATE TABLE IF NOT EXISTS {ENTITY_RELATIONSHIPS_TABLE} (
                relationship_id STRING NOT NULL,
                relationship_key STRING,
                left_table STRING,
                left_column STRING,
                right_table STRING,
                right_column STRING,
                join_condition STRING,
                relationship_type STRING,
                confidence_score DOUBLE,
                evidence STRING,
                status STRING,
                source STRING,
                created_by STRING,
                created_at STRING,
                updated_at STRING
            ) USING DELTA
        """,
    }
    for name, ddl in ddls.items():
        qry_exec(ddl, token, warehouse_id, context=f"ensure_{name}", raise_on_error=False)


def _first_value(sql: str, field: str, token: str, warehouse_id: str = "") -> str:
    df = qry(sql, token, warehouse_id, context="framework_registry_lookup", raise_on_error=False)
    if df is None or df.empty or field not in df.columns:
        return ""
    return str(df.iloc[0].get(field) or "").strip()


def upsert_rule_template(
    *,
    name: str,
    rule_type: str,
    description: str = "",
    parameters: dict[str, Any] | None = None,
    ai_generated: bool = True,
    confidence_score: float = 0.0,
    domain: str = "",
    layer: str = "",
    status: str = "draft",
    source: str = "phase1",
    token: str,
    warehouse_id: str = "",
) -> str:
    ensure_phase1_tables(token, warehouse_id)
    parameters = parameters or {}
    template_key = _stable_key(name, rule_type, json.dumps(parameters, sort_keys=True, default=str))
    existing_id = _first_value(
        f"SELECT template_id FROM {RULE_TEMPLATES_TABLE} WHERE template_key = {sql_quote(template_key)} ORDER BY updated_at DESC LIMIT 1",
        "template_id",
        token,
        warehouse_id,
    )
    now = _now()
    if existing_id:
        qry_exec(
            f"""
            UPDATE {RULE_TEMPLATES_TABLE}
            SET description = {sql_quote(description)},
                parameters_json = {json_sql(parameters)},
                ai_generated = {sql_bool(ai_generated)},
                confidence_score = {sql_float(confidence_score)},
                domain = {sql_quote(domain)},
                layer = {sql_quote(layer)},
                status = {sql_quote(status)},
                source = {sql_quote(source)},
                updated_at = {sql_quote(now)}
            WHERE template_id = {sql_quote(existing_id)}
            """,
            token,
            warehouse_id,
            context="update_rule_template",
            raise_on_error=False,
        )
        return existing_id

    template_id = str(uuid.uuid4())
    qry_exec(
        f"""
        INSERT INTO {RULE_TEMPLATES_TABLE}
          (template_id, template_key, name, rule_type, description, parameters_json,
           ai_generated, confidence_score, domain, layer, status, source, created_at, updated_at)
        VALUES
          ({sql_quote(template_id)}, {sql_quote(template_key)}, {sql_quote(name)}, {sql_quote(rule_type)},
           {sql_quote(description)}, {json_sql(parameters)}, {sql_bool(ai_generated)},
           {sql_float(confidence_score)}, {sql_quote(domain)}, {sql_quote(layer)}, {sql_quote(status)},
           {sql_quote(source)}, {sql_quote(now)}, {sql_quote(now)})
        """,
        token,
        warehouse_id,
        context="insert_rule_template",
        raise_on_error=False,
    )
    return template_id


def upsert_rule_instance(
    *,
    template_id: str,
    table_fqn: str,
    column_name: str = "",
    status: str = "draft",
    thresholds: dict[str, Any] | None = None,
    source_rule_id: str = "",
    source_mapping_id: str = "",
    token: str,
    warehouse_id: str = "",
) -> str:
    ensure_phase1_tables(token, warehouse_id)
    catalog, schema, table = _split_fqn(table_fqn)
    thresholds = thresholds or {}
    instance_key = _stable_key(template_id, table_fqn, column_name, source_rule_id, source_mapping_id)
    existing_id = _first_value(
        f"SELECT instance_id FROM {RULE_INSTANCES_TABLE} WHERE instance_key = {sql_quote(instance_key)} ORDER BY updated_at DESC LIMIT 1",
        "instance_id",
        token,
        warehouse_id,
    )
    now = _now()
    if existing_id:
        qry_exec(
            f"""
            UPDATE {RULE_INSTANCES_TABLE}
            SET status = {sql_quote(status)},
                thresholds_json = {json_sql(thresholds)},
                source_rule_id = {sql_quote(source_rule_id)},
                source_mapping_id = {sql_quote(source_mapping_id)},
                updated_at = {sql_quote(now)}
            WHERE instance_id = {sql_quote(existing_id)}
            """,
            token,
            warehouse_id,
            context="update_rule_instance",
            raise_on_error=False,
        )
        return existing_id

    instance_id = str(uuid.uuid4())
    qry_exec(
        f"""
        INSERT INTO {RULE_INSTANCES_TABLE}
          (instance_id, instance_key, template_id, catalog_name, schema_name, table_name, column_name,
           status, thresholds_json, source_rule_id, source_mapping_id, created_at, updated_at,
           last_approved_by, last_approved_at)
        VALUES
          ({sql_quote(instance_id)}, {sql_quote(instance_key)}, {sql_quote(template_id)}, {sql_quote(catalog)},
           {sql_quote(schema)}, {sql_quote(table)}, {sql_quote(column_name)}, {sql_quote(status)},
           {json_sql(thresholds)}, {sql_quote(source_rule_id)}, {sql_quote(source_mapping_id)},
           {sql_quote(now)}, {sql_quote(now)}, '', '')
        """,
        token,
        warehouse_id,
        context="insert_rule_instance",
        raise_on_error=False,
    )
    return instance_id




def record_rule_run(
    *,
    run_id: str,
    instance_id: str,
    status: str,
    failed_count: int,
    total_count: int,
    table_fqn: str,
    column_name: str = "",
    source_rule_id: str = "",
    source_mapping_id: str = "",
    query_text: str = "",
    compute_mode: str = "sql_warehouse",
    delta_version: int | None = None,
    token: str,
    warehouse_id: str = "",
) -> dict[str, str]:
    ensure_phase1_tables(token, warehouse_id)
    now = _now()
    rule_run_id = str(uuid.uuid4())
    qry_exec(
        f"""
        INSERT INTO {RULE_RUNS_TABLE}
          (rule_run_id, run_id, instance_id, run_timestamp, delta_version, status, failed_count, total_count,
           table_fqn, column_name, source_rule_id, source_mapping_id, query_text, compute_mode, created_at, updated_at)
        VALUES
          ({sql_quote(rule_run_id)}, {sql_quote(run_id)}, {sql_quote(instance_id)}, {sql_quote(now)}, {sql_int(delta_version or 0)},
           {sql_quote(status)}, {sql_int(failed_count)}, {sql_int(total_count)}, {sql_quote(table_fqn)}, {sql_quote(column_name)},
           {sql_quote(source_rule_id)}, {sql_quote(source_mapping_id)}, {sql_quote(query_text)}, {sql_quote(compute_mode)},
           {sql_quote(now)}, {sql_quote(now)})
        """,
        token,
        warehouse_id,
        context="insert_rule_run",
        raise_on_error=False,
    )
    return {"rule_run_id": rule_run_id, "instance_id": instance_id}


def record_rule_failures(
    *,
    run_id: str,
    rule_run_id: str,
    instance_id: str,
    failures: list[dict[str, Any]] | list[Any],
    table_fqn: str,
    column_name: str = "",
    source_rule_id: str = "",
    source_mapping_id: str = "",
    token: str,
    warehouse_id: str = "",
) -> list[str]:
    ensure_phase1_tables(token, warehouse_id)
    failure_ids: list[str] = []
    for failure in failures or []:
        payload = failure if isinstance(failure, dict) else {"value": failure}
        failure_id = str(uuid.uuid4())
        reason = str(payload.get("failure_reason") or payload.get("reason") or "Rule validation failed")
        primary_keys = payload.get("primary_keys") or payload.get("keys") or {}
        qry_exec(
            f"""
            INSERT INTO {RULE_FAILURES_TABLE}
              (failure_id, run_id, rule_run_id, instance_id, primary_keys_json, failure_reason, snapshot_json,
               table_fqn, column_name, source_rule_id, source_mapping_id, created_at)
            VALUES
              ({sql_quote(failure_id)}, {sql_quote(run_id)}, {sql_quote(rule_run_id)}, {sql_quote(instance_id)},
               {json_sql(primary_keys)}, {sql_quote(reason)}, {json_sql(payload)}, {sql_quote(table_fqn)},
               {sql_quote(column_name)}, {sql_quote(source_rule_id)}, {sql_quote(source_mapping_id)}, {sql_quote(_now())})
            """,
            token,
            warehouse_id,
            context="insert_rule_failure",
            raise_on_error=False,
        )
        failure_ids.append(failure_id)
    return failure_ids
def ensure_learning_state(instance_id: str, *, baseline_metrics: dict[str, Any] | None = None, thresholds: dict[str, Any] | None = None, token: str, warehouse_id: str = "") -> None:
    ensure_phase1_tables(token, warehouse_id)
    existing_id = _first_value(
        f"SELECT instance_id FROM {RULE_LEARNING_STATE_TABLE} WHERE instance_id = {sql_quote(instance_id)} LIMIT 1",
        "instance_id",
        token,
        warehouse_id,
    )
    if existing_id:
        return
    now = _now()
    qry_exec(
        f"""
        INSERT INTO {RULE_LEARNING_STATE_TABLE}
          (instance_id, baseline_metrics_json, drift_score, noise_score, last_updated,
           auto_tuned_thresholds_json, last_run_status, last_failure_rate, run_count, failure_events)
        VALUES
          ({sql_quote(instance_id)}, {json_sql(baseline_metrics or {})}, 0.0, 0.0, {sql_quote(now)},
           {json_sql(thresholds or {})}, '', 0.0, 0, 0)
        """,
        token,
        warehouse_id,
        context="insert_learning_state",
        raise_on_error=False,
    )


def update_learning_state_from_run(instance_id: str, *, status: str, failed_count: int, total_count: int, token: str, warehouse_id: str = "") -> None:
    ensure_phase1_tables(token, warehouse_id)
    ensure_learning_state(instance_id, token=token, warehouse_id=warehouse_id)
    now = _now()
    df = qry(
        f"SELECT run_count, failure_events FROM {RULE_LEARNING_STATE_TABLE} WHERE instance_id = {sql_quote(instance_id)} LIMIT 1",
        token,
        warehouse_id,
        context="load_learning_state",
        raise_on_error=False,
    )
    run_count = int(df.iloc[0].get("run_count") or 0) if df is not None and not df.empty else 0
    failure_events = int(df.iloc[0].get("failure_events") or 0) if df is not None and not df.empty else 0
    failure_rate = float(failed_count / max(total_count, 1))
    qry_exec(
        f"""
        UPDATE {RULE_LEARNING_STATE_TABLE}
        SET last_updated = {sql_quote(now)},
            last_run_status = {sql_quote(status)},
            last_failure_rate = {sql_float(failure_rate)},
            run_count = {sql_int(run_count + 1)},
            failure_events = {sql_int(failure_events + (1 if failed_count > 0 else 0))}
        WHERE instance_id = {sql_quote(instance_id)}
        """,
        token,
        warehouse_id,
        context="update_learning_state_from_run",
        raise_on_error=False,
    )


def persist_ai_recommendation_assets(recommendation: dict[str, Any], *, table_fqn: str, token: str, warehouse_id: str = "") -> dict[str, str]:
    params = dict(recommendation.get("params") or {})
    target_column = str(recommendation.get("column_name") or "").strip()
    template_id = upsert_rule_template(
        name=str(recommendation.get("rule_name") or "ai_rule"),
        rule_type=str(recommendation.get("rule_family") or recommendation.get("rule_type") or "custom_sql"),
        description=str(recommendation.get("explanation") or recommendation.get("rule_description") or ""),
        parameters=params,
        ai_generated=True,
        confidence_score=float(recommendation.get("confidence") or recommendation.get("confidence_score") or 0.0),
        domain=params.get("domain") or "",
        layer=params.get("layer") or "",
        status="draft",
        source="ai_recommendation",
        token=token,
        warehouse_id=warehouse_id,
    )
    instance_id = upsert_rule_instance(
        template_id=template_id,
        table_fqn=table_fqn,
        column_name=target_column,
        status="draft",
        thresholds=params,
        source_rule_id=str(recommendation.get("rule_id") or ""),
        source_mapping_id=str(recommendation.get("mapping_id") or ""),
        token=token,
        warehouse_id=warehouse_id,
    )
    ensure_learning_state(
        instance_id,
        baseline_metrics={
            "initial_confidence": float(recommendation.get("confidence") or recommendation.get("confidence_score") or 0.0),
            "table_fqn": table_fqn,
            "column_name": target_column,
        },
        thresholds=params,
        token=token,
        warehouse_id=warehouse_id,
    )
    return {"template_id": template_id, "instance_id": instance_id}


def persist_cross_table_assets(
    *,
    rule_name: str,
    rule_description: str,
    full_sql: str,
    involved_tables: list[str],
    severity: str,
    source_rule_id: str,
    token: str,
    warehouse_id: str = "",
) -> dict[str, Any]:
    template_id = upsert_rule_template(
        name=rule_name,
        rule_type="cross_table",
        description=rule_description,
        parameters={"involved_tables": involved_tables, "severity": severity, "predicate_sql": full_sql},
        ai_generated=True,
        confidence_score=0.8,
        domain="cross_table",
        layer="",
        status="draft",
        source="cross_table_rule",
        token=token,
        warehouse_id=warehouse_id,
    )
    instance_ids: list[str] = []
    for table_fqn in involved_tables:
        try:
            instance_ids.append(
                upsert_rule_instance(
                    template_id=template_id,
                    table_fqn=table_fqn,
                    column_name="",
                    status="draft",
                    thresholds={"severity": severity},
                    source_rule_id=source_rule_id,
                    token=token,
                    warehouse_id=warehouse_id,
                )
            )
        except Exception:
            continue
    return {"template_id": template_id, "instance_ids": instance_ids}


def upsert_entity_relationship(
    *,
    left_table: str,
    left_column: str,
    right_table: str,
    right_column: str,
    join_condition: str,
    relationship_type: str,
    confidence_score: float,
    evidence: str,
    status: str,
    source: str,
    created_by: str,
    token: str,
    warehouse_id: str = "",
) -> str:
    ensure_phase1_tables(token, warehouse_id)
    relationship_key = _stable_key(left_table, left_column, right_table, right_column, relationship_type)
    existing_id = _first_value(
        f"SELECT relationship_id FROM {ENTITY_RELATIONSHIPS_TABLE} WHERE relationship_key = {sql_quote(relationship_key)} ORDER BY updated_at DESC LIMIT 1",
        "relationship_id",
        token,
        warehouse_id,
    )
    now = _now()
    if existing_id:
        qry_exec(
            f"""
            UPDATE {ENTITY_RELATIONSHIPS_TABLE}
            SET join_condition = {sql_quote(join_condition)},
                confidence_score = {sql_float(confidence_score)},
                evidence = {sql_quote(evidence)},
                status = {sql_quote(status)},
                source = {sql_quote(source)},
                updated_at = {sql_quote(now)}
            WHERE relationship_id = {sql_quote(existing_id)}
            """,
            token,
            warehouse_id,
            context="update_entity_relationship",
            raise_on_error=False,
        )
        return existing_id
    relationship_id = str(uuid.uuid4())
    qry_exec(
        f"""
        INSERT INTO {ENTITY_RELATIONSHIPS_TABLE}
          (relationship_id, relationship_key, left_table, left_column, right_table, right_column,
           join_condition, relationship_type, confidence_score, evidence, status, source,
           created_by, created_at, updated_at)
        VALUES
          ({sql_quote(relationship_id)}, {sql_quote(relationship_key)}, {sql_quote(left_table)}, {sql_quote(left_column)},
           {sql_quote(right_table)}, {sql_quote(right_column)}, {sql_quote(join_condition)},
           {sql_quote(relationship_type)}, {sql_float(confidence_score)}, {sql_quote(evidence)},
           {sql_quote(status)}, {sql_quote(source)}, {sql_quote(created_by)}, {sql_quote(now)}, {sql_quote(now)})
        """,
        token,
        warehouse_id,
        context="insert_entity_relationship",
        raise_on_error=False,
    )
    return relationship_id


def get_entity_relationship_edges(table_fqns: list[str], token: str, warehouse_id: str = "") -> list[dict[str, Any]]:
    if not table_fqns:
        return []
    ensure_phase1_tables(token, warehouse_id)
    safe_tables = ", ".join(sql_quote(safe_fqn(t)) for t in table_fqns)
    df = qry(
        f"""
        SELECT left_table, left_column, right_table, right_column, relationship_type,
               confidence_score, evidence, status, source
        FROM {ENTITY_RELATIONSHIPS_TABLE}
        WHERE left_table IN ({safe_tables}) OR right_table IN ({safe_tables})
        ORDER BY updated_at DESC
        """,
        token,
        warehouse_id,
        context="get_entity_relationship_edges",
        raise_on_error=False,
    )
    if df is None or df.empty:
        return []
    rows: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        rows.append({
            "source_table": str(row.get("left_table") or ""),
            "source_column": str(row.get("left_column") or ""),
            "ref_table": str(row.get("right_table") or ""),
            "ref_column": str(row.get("right_column") or ""),
            "source": str(row.get("source") or "entity_relationships"),
            "confidence": float(row.get("confidence_score") or 0.0),
            "evidence": str(row.get("evidence") or "Stored entity relationship"),
            "constraint_name": str(row.get("relationship_type") or "relationship"),
            "is_user_declared": "true" if str(row.get("status") or "").lower() == "approved" else "false",
        })
    return rows


def ensure_instance_for_result(item: dict[str, Any], token: str, warehouse_id: str = "") -> str:
    table_fqn = str(item.get("table_fqn") or "").strip()
    if not table_fqn:
        return ""
    source_rule_id = str(item.get("rule_id") or "").strip()
    source_mapping_id = str(item.get("mapping_id") or "").strip()
    instance_key_parts = [source_mapping_id or source_rule_id or "adhoc", table_fqn, str(item.get("column_name") or "")]
    instance_key = _stable_key(*instance_key_parts)
    existing_id = _first_value(
        f"SELECT instance_id FROM {RULE_INSTANCES_TABLE} WHERE instance_key = {sql_quote(instance_key)} ORDER BY updated_at DESC LIMIT 1",
        "instance_id",
        token,
        warehouse_id,
    )
    if existing_id:
        return existing_id
    template_id = upsert_rule_template(
        name=str(item.get("rule_name") or source_rule_id or "execution_rule"),
        rule_type=str(item.get("rule_type") or "custom_sql"),
        description=str(item.get("validation_error") or "Execution-backed rule instance"),
        parameters={"query": str(item.get("query") or "")},
        ai_generated=False,
        confidence_score=1.0,
        domain="execution",
        status="active",
        source="execution_result",
        token=token,
        warehouse_id=warehouse_id,
    )
    return upsert_rule_instance(
        template_id=template_id,
        table_fqn=table_fqn,
        column_name=str(item.get("column_name") or ""),
        status="active",
        thresholds={},
        source_rule_id=source_rule_id,
        source_mapping_id=source_mapping_id,
        token=token,
        warehouse_id=warehouse_id,
    )


def persist_rule_run_result(run_id: str, result_id: str, item: dict[str, Any], *, requested_at: str, token: str, warehouse_id: str = "") -> tuple[str, str]:
    ensure_phase1_tables(token, warehouse_id)
    instance_id = ensure_instance_for_result(item, token, warehouse_id)
    rule_run_id = str(uuid.uuid4())
    failed_count = int(item.get("failure_count", 0) or 0)
    total_count = max(1, failed_count if failed_count > 0 else 1)
    qry_exec(
        f"""
        INSERT INTO {RULE_RUNS_TABLE}
          (rule_run_id, run_id, instance_id, run_timestamp, delta_version, status, failed_count,
           total_count, table_fqn, column_name, source_rule_id, source_mapping_id, query_text,
           compute_mode, created_at, updated_at)
        VALUES
          ({sql_quote(rule_run_id)}, {sql_quote(run_id)}, {sql_quote(instance_id)}, {sql_quote(requested_at)}, NULL,
           {sql_quote(str(item.get('status') or ''))}, {sql_int(failed_count)}, {sql_int(total_count)},
           {sql_quote(str(item.get('table_fqn') or ''))}, {sql_quote(str(item.get('column_name') or ''))},
           {sql_quote(str(item.get('rule_id') or ''))}, {sql_quote(str(item.get('mapping_id') or ''))},
           {sql_quote(str(item.get('query') or ''))}, {sql_quote(str(item.get('compute_mode') or 'sql_warehouse'))},
           {sql_quote(requested_at)}, {sql_quote(requested_at)})
        """,
        token,
        warehouse_id,
        context="insert_rule_run_result",
        raise_on_error=False,
    )
    update_learning_state_from_run(
        instance_id,
        status=str(item.get("status") or ""),
        failed_count=failed_count,
        total_count=total_count,
        token=token,
        warehouse_id=warehouse_id,
    )
    return rule_run_id, instance_id


def persist_rule_failure(
    *,
    run_id: str,
    rule_run_id: str,
    instance_id: str,
    item: dict[str, Any],
    payload: dict[str, Any],
    business_key: str,
    requested_at: str,
    token: str,
    warehouse_id: str = "",
) -> str:
    ensure_phase1_tables(token, warehouse_id)
    failure_id = str(uuid.uuid4())
    qry_exec(
        f"""
        INSERT INTO {RULE_FAILURES_TABLE}
          (failure_id, run_id, rule_run_id, instance_id, primary_keys_json, failure_reason, snapshot_json,
           table_fqn, column_name, source_rule_id, source_mapping_id, created_at)
        VALUES
          ({sql_quote(failure_id)}, {sql_quote(run_id)}, {sql_quote(rule_run_id)}, {sql_quote(instance_id)},
           {json_sql({"business_key": business_key})},
           {sql_quote(str(item.get('validation_error') or item.get('rule_name') or 'Rule failure'))},
           {json_sql(payload)}, {sql_quote(str(item.get('table_fqn') or ''))}, {sql_quote(str(item.get('column_name') or ''))},
           {sql_quote(str(item.get('rule_id') or ''))}, {sql_quote(str(item.get('mapping_id') or ''))}, {sql_quote(requested_at)})
        """,
        token,
        warehouse_id,
        context="insert_rule_failure",
        raise_on_error=False,
    )
    return failure_id
