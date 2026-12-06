from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from trustgrid.tg_config import EVENT_LOG_TABLE, SUBSYSTEM_HEALTH_TABLE
from trustgrid.tg_db import json_sql, qry, qry_exec, sql_float, sql_quote


SUBSYSTEMS = {
    'sql', 'unity_catalog', 'ai', 'learning', 'incidents', 'recommendations', 'autonomy', 'integrations'
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_observability_tables(token: str, warehouse_id: str = '') -> None:
    ddls = [
        f"""
        CREATE TABLE IF NOT EXISTS {EVENT_LOG_TABLE} (
            event_id STRING NOT NULL,
            event_type STRING,
            subsystem STRING,
            severity STRING,
            message STRING,
            payload_json STRING,
            related_entity_type STRING,
            related_entity_key STRING,
            created_at STRING
        ) USING DELTA
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {SUBSYSTEM_HEALTH_TABLE} (
            subsystem STRING NOT NULL,
            status STRING,
            status_message STRING,
            score DOUBLE,
            payload_json STRING,
            updated_at STRING
        ) USING DELTA
        """,
    ]
    for ddl in ddls:
        qry_exec(ddl, token, warehouse_id, context='ensure_observability_tables', raise_on_error=False)


def record_event(
    *,
    event_type: str,
    subsystem: str,
    severity: str = 'info',
    message: str = '',
    payload: dict[str, Any] | None = None,
    related_entity_type: str = '',
    related_entity_key: str = '',
    token: str,
    warehouse_id: str = '',
) -> str:
    ensure_observability_tables(token, warehouse_id)
    event_id = str(uuid.uuid4())
    qry_exec(
        f"""
        INSERT INTO {EVENT_LOG_TABLE}
          (event_id, event_type, subsystem, severity, message, payload_json, related_entity_type, related_entity_key, created_at)
        VALUES
          ({sql_quote(event_id)}, {sql_quote(event_type)}, {sql_quote(subsystem)}, {sql_quote(severity)},
           {sql_quote(message)}, {json_sql(payload or {})}, {sql_quote(related_entity_type)}, {sql_quote(related_entity_key)}, {sql_quote(_now())})
        """,
        token,
        warehouse_id,
        context='record_event',
        raise_on_error=False,
    )
    return event_id


def upsert_subsystem_health(
    *,
    subsystem: str,
    status: str,
    status_message: str = '',
    score: float = 1.0,
    payload: dict[str, Any] | None = None,
    token: str,
    warehouse_id: str = '',
) -> None:
    ensure_observability_tables(token, warehouse_id)
    now = _now()
    qry_exec(
        f"""
        MERGE INTO {SUBSYSTEM_HEALTH_TABLE} t
        USING (
          SELECT {sql_quote(subsystem)} AS subsystem,
                 {sql_quote(status)} AS status,
                 {sql_quote(status_message)} AS status_message,
                 {sql_float(score)} AS score,
                 {json_sql(payload or {})} AS payload_json,
                 {sql_quote(now)} AS updated_at
        ) s
        ON t.subsystem = s.subsystem
        WHEN MATCHED THEN UPDATE SET
          status = s.status,
          status_message = s.status_message,
          score = s.score,
          payload_json = s.payload_json,
          updated_at = s.updated_at
        WHEN NOT MATCHED THEN INSERT *
        """,
        token,
        warehouse_id,
        context='upsert_subsystem_health',
        raise_on_error=False,
    )


def get_subsystem_health_snapshot(token: str, warehouse_id: str = '') -> list[dict[str, Any]]:
    ensure_observability_tables(token, warehouse_id)
    df = qry(
        f"SELECT * FROM {SUBSYSTEM_HEALTH_TABLE} ORDER BY subsystem",
        token,
        warehouse_id,
        context='get_subsystem_health_snapshot',
        raise_on_error=False,
    )
    if df is None or df.empty:
        return []
    rows = df.fillna('').to_dict(orient='records')
    for row in rows:
        try:
            row['payload'] = json.loads(row.get('payload_json') or '{}')
        except Exception:
            row['payload'] = {}
    return rows
