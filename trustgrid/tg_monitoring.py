from __future__ import annotations

try:
    from .tg_models import MonitoringTarget
except ImportError:
    from tg_models import MonitoringTarget


def monitoring_table_sql(table_name: str) -> str:
    return f"""
    CREATE TABLE IF NOT EXISTS {table_name} (
      table_fqn STRING,
      table_name STRING,
      is_monitored BOOLEAN,
      activation_mode STRING,
      active_rule_count INT,
      trigger_mode STRING,
      run_strategy STRING,
      cdf_enabled BOOLEAN,
      priority INT,
      last_seen_version BIGINT,
      last_processed_version BIGINT,
      last_event_ts TIMESTAMP,
      last_operation STRING,
      last_run_at TIMESTAMP,
      updated_at TIMESTAMP
    ) USING DELTA
    """.strip()


def describe_history_sql(table_fqn: str) -> str:
    return f"DESCRIBE HISTORY {table_fqn}"


def should_run_table(target: MonitoringTarget, latest_version: int | None) -> bool:
    if latest_version is None:
        return False
    if target.last_seen_version is None:
        return True
    return latest_version > target.last_seen_version


def update_monitor_version_sql(table_name: str, table_fqn: str, latest_version: int) -> str:
    return f"""
    MERGE INTO {table_name} t
    USING (SELECT '{table_fqn}' AS table_fqn, {int(latest_version)} AS last_seen_version) s
    ON t.table_fqn = s.table_fqn
    WHEN MATCHED THEN UPDATE SET t.table_name = s.table_fqn, t.is_monitored = true, t.trigger_mode = coalesce(t.trigger_mode, 'delta_version'), t.run_strategy = coalesce(t.run_strategy, 'hybrid'), t.last_seen_version = s.last_seen_version, t.updated_at = current_timestamp(), t.last_run_at = current_timestamp()
    WHEN NOT MATCHED THEN INSERT (table_fqn, table_name, is_monitored, activation_mode, active_rule_count, trigger_mode, run_strategy, cdf_enabled, priority, last_seen_version, last_processed_version, last_event_ts, last_operation, last_run_at, updated_at)
    VALUES (s.table_fqn, s.table_fqn, true, 'selective', 0, 'delta_version', 'hybrid', false, 3, s.last_seen_version, null, current_timestamp(), 'bootstrap', current_timestamp(), current_timestamp())
    """.strip()
