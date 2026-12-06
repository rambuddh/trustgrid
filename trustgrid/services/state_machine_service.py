from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from trustgrid.tg_config import AUTONOMOUS_DECISIONS_TABLE, INCIDENTS_TABLE, RECOMMENDATIONS_TABLE
from trustgrid.tg_db import json_sql, qry, qry_exec, sql_float, sql_quote
from trustgrid.services.observability_service import record_event

RECOMMENDATION_TRANSITIONS = {
    'open': {'reviewed', 'approved', 'rejected', 'expired'},
    'reviewed': {'approved', 'rejected', 'expired'},
    'approved': {'in_progress', 'rejected', 'expired'},
    'in_progress': {'applied', 'rejected'},
    'applied': set(),
    'rejected': set(),
    'expired': set(),
}

INCIDENT_TRANSITIONS = {
    'open': {'triaged', 'in_progress', 'resolved', 'suppressed'},
    'triaged': {'in_progress', 'resolved', 'suppressed'},
    'in_progress': {'resolved', 'suppressed'},
    'resolved': {'open'},
    'suppressed': {'open', 'resolved'},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fetch_current_status(table: str, key_col: str, key: str, token: str, warehouse_id: str = '') -> str:
    df = qry(
        f"SELECT status FROM {table} WHERE {key_col} = {sql_quote(key)} ORDER BY updated_at DESC LIMIT 1",
        token,
        warehouse_id,
        context='fetch_current_status',
        raise_on_error=False,
    )
    if df is None or df.empty:
        return ''
    return str(df.iloc[0].get('status') or '')


def transition_recommendation_status(recommendation_id: str, new_status: str, *, token: str, warehouse_id: str = '', actor: str = 'system') -> tuple[bool, str]:
    current = _fetch_current_status(RECOMMENDATIONS_TABLE, 'recommendation_id', recommendation_id, token, warehouse_id)
    if not current:
        return False, 'Recommendation not found.'
    allowed = RECOMMENDATION_TRANSITIONS.get(current, set())
    if new_status not in allowed:
        return False, f'Invalid transition: {current} -> {new_status}'
    now = _now()
    acted_at_sql = f", acted_at = {sql_quote(now)}" if new_status in {'applied', 'rejected', 'expired'} else ''
    qry_exec(
        f"UPDATE {RECOMMENDATIONS_TABLE} SET status = {sql_quote(new_status)}, updated_at = {sql_quote(now)} {acted_at_sql} WHERE recommendation_id = {sql_quote(recommendation_id)}",
        token,
        warehouse_id,
        context='transition_recommendation_status',
        raise_on_error=False,
    )
    record_event(event_type='recommendation_status_changed', subsystem='recommendations', severity='info', message=f'{current} -> {new_status}', payload={'actor': actor}, related_entity_type='recommendation', related_entity_key=recommendation_id, token=token, warehouse_id=warehouse_id)
    return True, f'{current} -> {new_status}'


def apply_recommendation(recommendation_id: str, *, token: str, warehouse_id: str = '', actor: str = 'system') -> tuple[bool, str]:
    df = qry(
        f"SELECT * FROM {RECOMMENDATIONS_TABLE} WHERE recommendation_id = {sql_quote(recommendation_id)} LIMIT 1",
        token,
        warehouse_id,
        context='get_recommendation_for_apply',
        raise_on_error=False,
    )
    if df is None or df.empty:
        return False, 'Recommendation not found.'
    row = df.iloc[0].fillna('').to_dict()
    current = str(row.get('status') or '')
    if current not in {'approved', 'in_progress'}:
        return False, f'Recommendation must be approved before apply. Current status: {current}'
    now = _now()
    qry_exec(
        f"""
        INSERT INTO {AUTONOMOUS_DECISIONS_TABLE}
          (decision_id, decision_type, entity_type, entity_key, decision_summary, recommended_action,
           confidence_score, status, evidence_json, created_at, updated_at)
        VALUES
          (uuid(), 'recommendation_apply', {sql_quote(str(row.get('entity_type') or 'entity'))},
           {sql_quote(str(row.get('entity_key') or ''))}, {sql_quote(str(row.get('title') or 'Recommendation applied'))},
           {sql_quote(str(row.get('recommendation_type') or 'apply'))}, {sql_float(float(row.get('confidence_score') or 0.0))},
           'applied', {json_sql({'recommendation_id': recommendation_id, 'actor': actor})}, {sql_quote(now)}, {sql_quote(now)})
        """,
        token,
        warehouse_id,
        context='apply_recommendation',
        raise_on_error=False,
    )
    qry_exec(
        f"UPDATE {RECOMMENDATIONS_TABLE} SET status = 'applied', acted_at = {sql_quote(now)}, updated_at = {sql_quote(now)} WHERE recommendation_id = {sql_quote(recommendation_id)}",
        token,
        warehouse_id,
        context='mark_recommendation_applied',
        raise_on_error=False,
    )
    record_event(event_type='recommendation_applied', subsystem='autonomy', severity='info', message=str(row.get('title') or recommendation_id), payload={'actor': actor}, related_entity_type='recommendation', related_entity_key=recommendation_id, token=token, warehouse_id=warehouse_id)
    return True, 'Recommendation applied.'


def transition_incident_status(incident_id: str, new_status: str, *, token: str, warehouse_id: str = '', actor: str = 'system', resolution_notes: str = '') -> tuple[bool, str]:
    current = _fetch_current_status(INCIDENTS_TABLE, 'incident_id', incident_id, token, warehouse_id)
    if not current:
        return False, 'Incident not found.'
    allowed = INCIDENT_TRANSITIONS.get(current, set())
    if new_status not in allowed:
        return False, f'Invalid transition: {current} -> {new_status}'
    now = _now()
    note_sql = f", resolution_notes = {sql_quote(resolution_notes)}" if resolution_notes else ''
    qry_exec(
        f"UPDATE {INCIDENTS_TABLE} SET status = {sql_quote(new_status)}, updated_at = {sql_quote(now)} {note_sql} WHERE incident_id = {sql_quote(incident_id)}",
        token,
        warehouse_id,
        context='transition_incident_status',
        raise_on_error=False,
    )
    record_event(event_type='incident_status_changed', subsystem='incidents', severity='info', message=f'{current} -> {new_status}', payload={'actor': actor}, related_entity_type='incident', related_entity_key=incident_id, token=token, warehouse_id=warehouse_id)
    return True, f'{current} -> {new_status}'
