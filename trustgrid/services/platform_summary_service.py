from __future__ import annotations

import json
from typing import Any

from trustgrid.tg_config import (
    ALERT_EVENTS_TABLE,
    AUTONOMOUS_DECISIONS_TABLE,
    FAILED_RECORDS_TABLE,
    INCIDENTS_TABLE,
    RECOMMENDATIONS_TABLE,
    RULE_FAILURES_TABLE,
    RULE_INSTANCES_TABLE,
    RULE_RUNS_TABLE,
    RULE_TEMPLATES_TABLE,
    TABLE_REGISTRY_TABLE,
)
from trustgrid.tg_db import qry, sql_quote
from trustgrid.domain.autonomy.service import build_autonomy_control_tower, list_decision_queue
from trustgrid.domain.incidents.service import group_incidents_by_table
from trustgrid.services.learning_service import list_learning_recommendations
from trustgrid.services.observability_service import get_subsystem_health_snapshot
from trustgrid.services.integration_delivery_service import summarize_delivery_status
from trustgrid.services.recommendation_service import list_recommendations, summarize_recommendation_queue


def _safe_qry(sql: str, token: str, warehouse_id: str = '', context: str = 'platform_summary'):
    df = qry(sql, token, warehouse_id, context=context, raise_on_error=False)
    return df if df is not None else None


def get_control_tower_snapshot(token: str, warehouse_id: str = '', mode: str = 'recommend') -> dict[str, Any]:
    tower = build_autonomy_control_tower(token, warehouse_id, mode=mode)
    failed_df = _safe_qry(f"SELECT COUNT(*) AS failure_rows FROM {RULE_FAILURES_TABLE}", token, warehouse_id, 'ct_failures')
    alert_df = _safe_qry(f"SELECT status, COUNT(*) AS c FROM {ALERT_EVENTS_TABLE} GROUP BY status", token, warehouse_id, 'ct_alerts')
    decision_df = _safe_qry(f"SELECT status, COUNT(*) AS c FROM {AUTONOMOUS_DECISIONS_TABLE} GROUP BY status", token, warehouse_id, 'ct_decisions')
    health = get_subsystem_health_snapshot(token, warehouse_id)
    open_incidents = int(tower.get('incidents', {}).get('open', 0))
    open_recs = int(tower.get('recommendations', {}).get('open', 0))
    drift_watch = sum(1 for row in (tower.get('learning') or []) if float(row.get('drift_score') or 0) >= 0.45)
    failed_rows = int(failed_df.iloc[0]['failure_rows']) if failed_df is not None and not failed_df.empty else 0
    alert_status = {}
    if alert_df is not None and not alert_df.empty:
        for _, row in alert_df.iterrows():
            alert_status[str(row.get('status') or '')] = int(row.get('c') or 0)
    decisions = {}
    if decision_df is not None and not decision_df.empty:
        for _, row in decision_df.iterrows():
            decisions[str(row.get('status') or '')] = int(row.get('c') or 0)
    return {
        'kpis': {
            'open_incidents': open_incidents,
            'open_recommendations': open_recs,
            'drift_watch': drift_watch,
            'failed_rows': failed_rows,
            'mode': tower.get('policy').mode,
        },
        'recommended_actions': tower.get('recommended_actions', []),
        'incidents_by_table': group_incidents_by_table(tower.get('incidents', {}).get('rows', [])),
        'recommendations': list_recommendations(token, warehouse_id, status='open', limit=25),
        'learning': tower.get('learning', []),
        'alert_status': alert_status,
        'decision_status': decisions,
        'subsystem_health': health,
    }


def get_explorer_snapshot(token: str, warehouse_id: str = '', search: str = '', layer: str = ''):
    """
    Simple working version:
    - Directly reads tables from information_schema
    - Applies search + layer filtering
    """

    try:
        df = qry("""
            SELECT
                table_catalog AS catalog_name,
                table_schema AS schema_name,
                table_name
            FROM system.information_schema.tables
            WHERE table_type = 'BASE TABLE'
            LIMIT 500
        """, token, warehouse_id)
    except Exception:
        # fallback
        df = qry("""
            SELECT
                current_catalog() AS catalog_name,
                table_schema AS schema_name,
                table_name
            FROM information_schema.tables
            WHERE table_type = 'BASE TABLE'
            LIMIT 500
        """, token, warehouse_id)

    if df is None or df.empty:
        return []

    rows = []

    for _, r in df.iterrows():
        catalog = str(r.get('catalog_name') or '')
        schema = str(r.get('schema_name') or '')
        table = str(r.get('table_name') or '')

        fqn = f"{catalog}.{schema}.{table}" if catalog else f"{schema}.{table}"

        layer_val = ''
        name = fqn.lower()

        if 'bronze' in name:
            layer_val = 'bronze'
        elif 'silver' in name:
            layer_val = 'silver'
        elif 'gold' in name:
            layer_val = 'gold'

        # Apply search
        if search and search.lower() not in name:
            continue

        # Apply layer filter
        if layer and layer_val != layer:
            continue

        rows.append({
            'table_fqn': fqn,
            'layer': layer_val or '—',
            'coverage': 'not onboarded',
            'open_incidents': 0,
            'recommendations': 0,
            'last_run': '',
            'source': 'unity_catalog',
        })

    return rows


def list_investigation_cases(token: str, warehouse_id: str = '', limit: int = 100) -> list[dict[str, Any]]:
    sql = f"""
    SELECT incident_id AS case_id,
           'incident' AS case_type,
           table_fqn,
           rule_name,
           summary AS label,
           severity,
           updated_at AS sort_ts
    FROM {INCIDENTS_TABLE}
    WHERE status IN ('open','triaged','in_progress')
    UNION ALL
    SELECT DISTINCT failure_id AS case_id,
           'failure' AS case_type,
           table_fqn,
           COALESCE(rule_name, source_rule_id, instance_id) AS rule_name,
           CONCAT('Failure evidence — ', table_fqn) AS label,
           'warning' AS severity,
           created_at AS sort_ts
    FROM {RULE_FAILURES_TABLE}
    ORDER BY sort_ts DESC
    LIMIT {int(limit)}
    """
    df = _safe_qry(sql, token, warehouse_id, 'list_investigation_cases')
    if df is None or df.empty:
        return []
    return df.fillna('').to_dict(orient='records')


def get_investigation_case_detail(case_id: str, case_type: str, token: str, warehouse_id: str = '') -> dict[str, Any]:
    case_type = str(case_type or 'incident')
    if case_type == 'incident':
        incident_df = _safe_qry(f"SELECT * FROM {INCIDENTS_TABLE} WHERE incident_id = {sql_quote(case_id)} LIMIT 1", token, warehouse_id, 'incident_case_detail')
        if incident_df is None or incident_df.empty:
            return {}
        row = incident_df.iloc[0].fillna('').to_dict()
        timeline_df = _safe_qry(f"SELECT * FROM {ALERT_EVENTS_TABLE} WHERE incident_id = {sql_quote(case_id)} ORDER BY updated_at DESC LIMIT 50", token, warehouse_id, 'incident_timeline')
        related_failures = _safe_qry(f"SELECT * FROM {RULE_FAILURES_TABLE} WHERE incident_id = {sql_quote(case_id)} ORDER BY created_at DESC LIMIT 50", token, warehouse_id, 'incident_failures')
        evidence = {}
        try:
            evidence = json.loads(row.get('evidence_json') or '{}')
        except Exception:
            evidence = {}
        return {
            'summary': row,
            'evidence': related_failures.fillna('').to_dict(orient='records') if related_failures is not None and not related_failures.empty else [],
            'timeline': timeline_df.fillna('').to_dict(orient='records') if timeline_df is not None and not timeline_df.empty else [],
            'lineage': evidence.get('lineage', []),
            'ai_summary': evidence.get('summary') or row.get('summary') or '',
        }
    failure_df = _safe_qry(f"SELECT * FROM {RULE_FAILURES_TABLE} WHERE failure_id = {sql_quote(case_id)} LIMIT 1", token, warehouse_id, 'failure_case_detail')
    if failure_df is None or failure_df.empty:
        return {}
    row = failure_df.iloc[0].fillna('').to_dict()
    similar = _safe_qry(
        f"SELECT * FROM {RULE_FAILURES_TABLE} WHERE table_fqn = {sql_quote(str(row.get('table_fqn') or ''))} ORDER BY created_at DESC LIMIT 50",
        token,
        warehouse_id,
        'failure_related',
    )
    payload = {}
    try:
        payload = json.loads(row.get('failed_payload_json') or '{}')
    except Exception:
        payload = {}
    return {
        'summary': row,
        'evidence': [row],
        'timeline': similar.fillna('').to_dict(orient='records') if similar is not None and not similar.empty else [],
        'lineage': payload.get('lineage', []),
        'ai_summary': f"Recent failure on {row.get('table_fqn') or 'unknown table'} for {row.get('column_name') or row.get('source_rule_id') or 'rule'}.",
    }


def get_rule_studio_snapshot(token: str, warehouse_id: str = '', table_fqn: str = '') -> dict[str, Any]:
    counts = {}
    for label, table in [('templates', RULE_TEMPLATES_TABLE), ('instances', RULE_INSTANCES_TABLE), ('runs', RULE_RUNS_TABLE), ('failures', RULE_FAILURES_TABLE)]:
        df = _safe_qry(f"SELECT COUNT(*) AS c FROM {table}", token, warehouse_id, f'rule_studio_{label}')
        counts[label] = int(df.iloc[0]['c']) if df is not None and not df.empty else 0
    open_rows = list_recommendations(token, warehouse_id, status='open', limit=250)
    scoped_rows = [r for r in open_rows if str(r.get('entity_key') or '').strip() == str(table_fqn).strip()] if table_fqn else []
    queue = {'open': len(scoped_rows), 'critical': 0, 'high': 0, 'medium': 0, 'low': 0}
    for row in scoped_rows:
        priority = str(row.get('priority') or 'medium').lower()
        if priority in queue:
            queue[priority] += 1
    return {'counts': counts, 'queue': queue, 'recommendations': scoped_rows[:10]}


def get_automation_center_snapshot(token: str, warehouse_id: str = '') -> dict[str, Any]:
    decisions_df = _safe_qry(f"SELECT recommended_action, status, COUNT(*) AS c FROM {AUTONOMOUS_DECISIONS_TABLE} GROUP BY recommended_action, status ORDER BY c DESC", token, warehouse_id, 'automation_decisions')
    alerts_df = _safe_qry(f"SELECT channel, status, COUNT(*) AS c FROM {ALERT_EVENTS_TABLE} GROUP BY channel, status ORDER BY c DESC", token, warehouse_id, 'automation_alerts')
    return {
        'decision_rows': decisions_df.fillna('').to_dict(orient='records') if decisions_df is not None and not decisions_df.empty else list_decision_queue(token, warehouse_id, status='open'),
        'alert_rows': alerts_df.fillna('').to_dict(orient='records') if alerts_df is not None and not alerts_df.empty else summarize_delivery_status(token, warehouse_id),
        'subsystem_health': get_subsystem_health_snapshot(token, warehouse_id),
    }
