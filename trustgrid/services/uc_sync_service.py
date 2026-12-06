"""
trustgrid/services/uc_sync_service.py
Service for synchronizing TrustGrid DQ health status back to Unity Catalog tags.
"""
from __future__ import annotations
import logging
from trustgrid.tg_db import qry, uc_set_table_tag, uc_set_column_tag
from trustgrid.tg_config import RULE_METRICS_TABLE

_log = logging.getLogger("trustgrid.uc_sync")

def sync_table_health_to_uc(table_fqn: str, token: str, warehouse_id: str = "") -> dict:
    """
    Fetch the latest pass rate for a table and sync it to Unity Catalog as a tag.
    """
    try:
        sql = f"""
            SELECT AVG(pass_rate) as avg_pass_rate
            FROM {RULE_METRICS_TABLE}
            WHERE table_fqn = '{table_fqn}'
              AND metric_date >= date_sub(current_date(), 7)
        """
        df = qry(sql, token, warehouse_id, context="uc_sync_table_health")
        if df.empty or df.iloc[0]["avg_pass_rate"] is None:
            return {"ok": False, "error": "No recent metrics found for table"}

        pass_rate = float(df.iloc[0]["avg_pass_rate"])
        health_status = "healthy" if pass_rate >= 0.95 else "degraded" if pass_rate >= 0.8 else "unhealthy"

        tag_val = f"{health_status} (avg {pass_rate:.1%})"
        ok = uc_set_table_tag(table_fqn, "tg_dq_health", tag_val, token, warehouse_id)

        return {
            "ok": ok,
            "table_fqn": table_fqn,
            "pass_rate": pass_rate,
            "health_status": health_status,
            "tag_value": tag_val
        }
    except Exception as exc:
        _log.error("Failed to sync table health for %s: %s", table_fqn, exc)
        return {"ok": False, "error": str(exc)}

def sync_column_health_to_uc(table_fqn: str, column_name: str, token: str, warehouse_id: str = "") -> dict:
    """
    Fetch the latest pass rate for a specific column and sync it to Unity Catalog.
    """
    try:
        sql = f"""
            SELECT AVG(pass_rate) as avg_pass_rate
            FROM {RULE_METRICS_TABLE}
            WHERE table_fqn = '{table_fqn}'
              AND column_name = '{column_name}'
              AND metric_date >= date_sub(current_date(), 7)
        """
        df = qry(sql, token, warehouse_id, context="uc_sync_column_health")
        if df.empty or df.iloc[0]["avg_pass_rate"] is None:
            return {"ok": False, "error": "No recent metrics found for column"}

        pass_rate = float(df.iloc[0]["avg_pass_rate"])
        health_status = "healthy" if pass_rate >= 0.95 else "degraded" if pass_rate >= 0.8 else "unhealthy"

        tag_val = f"{health_status} (avg {pass_rate:.1%})"
        ok = uc_set_column_tag(table_fqn, column_name, "tg_dq_health", tag_val, token, warehouse_id)

        return {
            "ok": ok,
            "table_fqn": table_fqn,
            "column_name": column_name,
            "pass_rate": pass_rate,
            "health_status": health_status,
            "tag_value": tag_val
        }
    except Exception as exc:
        _log.error("Failed to sync column health for %s.%s: %s", table_fqn, column_name, exc)
        return {"ok": False, "error": str(exc)}
