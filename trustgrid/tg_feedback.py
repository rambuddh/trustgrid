from __future__ import annotations

import json
try:
    from .tg_models import FeedbackEvent
except ImportError:
    from tg_models import FeedbackEvent


def feedback_table_sql(table_name: str) -> str:
    return f"""
    CREATE TABLE IF NOT EXISTS {table_name} (
      event_ts TIMESTAMP,
      table_fqn STRING,
      rule_name STRING,
      status STRING,
      reason STRING,
      original_prompt STRING,
      generated_payload STRING,
      final_payload STRING
    ) USING DELTA
    """.strip()


def _sql_str(value: str | None) -> str:
    if value is None:
        return "NULL"
    return "'" + str(value).replace("'", "''") + "'"

def save_feedback_event_sql(table_name: str, event: FeedbackEvent) -> str:
    return f"""
    INSERT INTO {table_name}
    VALUES (
      current_timestamp(),
      {_sql_str(event.table_fqn)},
      {_sql_str(event.rule_name)},
      {_sql_str(event.status)},
      {_sql_str(event.reason)},
      {_sql_str(event.original_prompt)},
      {_sql_str(json.dumps(event.generated_payload))},
      {_sql_str(json.dumps(event.final_payload))}
    )
    """.strip()

def similar_feedback_query(table_name: str, table_fqn: str, limit: int = 10) -> str:
    return f"""
    SELECT table_fqn, rule_name, status, reason, final_payload
    FROM {table_name}
    WHERE table_fqn = '{str(table_fqn).replace("'", "''")}'
    ORDER BY event_ts DESC
    LIMIT {int(limit)}
    """.strip()
