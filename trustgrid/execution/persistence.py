from __future__ import annotations

from typing import Any

from trustgrid.tg_execution import get_run_record, run_history, update_run_status
from trustgrid.services.framework_registry_service import (
    record_rule_failures,
    record_rule_run,
    update_learning_state_from_run,
)


def persist_run_outcome_to_framework(
    *,
    run_result: dict[str, Any],
    token: str,
    warehouse_id: str = "",
) -> list[dict[str, str]]:
    persisted: list[dict[str, str]] = []
    run_id = str(run_result.get("run_id") or "")
    for item in run_result.get("details") or []:
        instance_id = str(item.get("instance_id") or "")
        if not instance_id:
            continue
        record = record_rule_run(
            run_id=run_id,
            instance_id=instance_id,
            status=str(item.get("status") or "unknown"),
            failed_count=int(item.get("failure_count") or 0),
            total_count=int(item.get("evaluated_count") or item.get("total_count") or 0),
            table_fqn=str(item.get("table_fqn") or ""),
            column_name=str(item.get("column_name") or ""),
            source_rule_id=str(item.get("rule_id") or ""),
            source_mapping_id=str(item.get("mapping_id") or ""),
            query_text=str(item.get("compiled_sql") or item.get("query_text") or ""),
            compute_mode=str(run_result.get("execution_mode") or item.get("execution_mode") or "sql_warehouse"),
            token=token,
            warehouse_id=warehouse_id,
        )
        record_rule_failures(
            run_id=run_id,
            rule_run_id=record["rule_run_id"],
            instance_id=instance_id,
            failures=item.get("failed_records") or item.get("failed_rows") or [],
            table_fqn=str(item.get("table_fqn") or ""),
            column_name=str(item.get("column_name") or ""),
            source_rule_id=str(item.get("rule_id") or ""),
            source_mapping_id=str(item.get("mapping_id") or ""),
            token=token,
            warehouse_id=warehouse_id,
        )
        update_learning_state_from_run(
            instance_id,
            status=str(item.get("status") or "unknown"),
            failed_count=int(item.get("failure_count") or 0),
            total_count=int(item.get("evaluated_count") or item.get("total_count") or 0),
            token=token,
            warehouse_id=warehouse_id,
        )
        persisted.append({"instance_id": instance_id, "rule_run_id": record["rule_run_id"]})
    return persisted


__all__ = [
    "update_run_status",
    "run_history",
    "get_run_record",
    "persist_run_outcome_to_framework",
]
