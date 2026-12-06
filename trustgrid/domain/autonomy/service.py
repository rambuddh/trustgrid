from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from trustgrid.tg_config import AUTONOMOUS_DECISIONS_TABLE, RECOMMENDATIONS_TABLE
from trustgrid.tg_db import qry, qry_exec, sql_float, sql_quote, json_sql
from trustgrid.domain.autonomy.policies import AutonomyPolicy, policy_from_mode
from trustgrid.domain.incidents.service import get_incident_queue_snapshot
from trustgrid.services.incident_service import ensure_autonomous_tables
from trustgrid.services.integration_delivery_service import dispatch_decision_channels
from trustgrid.services.learning_service import list_learning_recommendations
from trustgrid.services.observability_service import record_event, upsert_subsystem_health
from trustgrid.services.recommendation_service import list_recommendations, summarize_recommendation_queue
from trustgrid.services.state_machine_service import transition_recommendation_status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _recommended_action(row: dict[str, Any]) -> str:
    rec_type = str(row.get('recommendation_type') or '').lower()
    if 'threshold' in rec_type:
        return 'tune_threshold'
    if 'incident' in rec_type:
        return 'open_incident'
    if 'rule' in rec_type or 'promote' in rec_type:
        return 'promote_rule'
    return rec_type or 'review_recommendation'


def _queue_open_decision(row: dict[str, Any], *, token: str, warehouse_id: str = '') -> str:
    ensure_autonomous_tables(token, warehouse_id)
    recommendation_id = str(row.get('recommendation_id') or '')
    existing = qry(
        f"SELECT decision_id FROM {AUTONOMOUS_DECISIONS_TABLE} WHERE entity_type = 'recommendation' AND entity_key = {sql_quote(recommendation_id)} AND status IN ('open','approved','in_progress') ORDER BY updated_at DESC LIMIT 1",
        token,
        warehouse_id,
        context='find_autonomy_decision',
        raise_on_error=False,
    )
    if existing is not None and not existing.empty:
        return str(existing.iloc[0].get('decision_id') or '')
    decision_id = str(uuid.uuid4())
    now = _now()
    qry_exec(
        f"""
        INSERT INTO {AUTONOMOUS_DECISIONS_TABLE}
          (decision_id, decision_type, entity_type, entity_key, decision_summary, recommended_action,
           confidence_score, status, evidence_json, created_at, updated_at)
        VALUES
          ({sql_quote(decision_id)}, 'recommendation', 'recommendation', {sql_quote(recommendation_id)},
           {sql_quote(str(row.get('title') or 'Recommendation'))}, {sql_quote(_recommended_action(row))},
           {sql_float(float(row.get('confidence_score') or 0.0))}, 'open',
           {json_sql({'recommendation_id': recommendation_id, 'priority': row.get('priority', 'medium')})},
           {sql_quote(now)}, {sql_quote(now)})
        """,
        token,
        warehouse_id,
        context='queue_autonomy_decision',
        raise_on_error=False,
    )
    try:
        record_event(
            event_type='autonomy_decision_created',
            subsystem='autonomy',
            severity='info',
            message=str(row.get('title') or 'Recommendation queued for review'),
            payload={'decision_id': decision_id, 'recommendation_id': recommendation_id},
            related_entity_type='recommendation',
            related_entity_key=recommendation_id,
            token=token,
            warehouse_id=warehouse_id,
        )
    except Exception:
        pass
    return decision_id


def queue_recommendation_actions(token: str, warehouse_id: str = '', mode: str = 'recommend', limit: int = 25) -> list[dict[str, Any]]:
    policy: AutonomyPolicy = policy_from_mode(mode)
    rows = list_recommendations(token, warehouse_id, status='open', limit=limit)
    queued: list[dict[str, Any]] = []
    for row in rows:
        confidence = float(row.get('confidence_score') or 0.0)
        if confidence < policy.min_confidence_for_action:
            continue
        decision_id = _queue_open_decision(row, token=token, warehouse_id=warehouse_id)
        queued.append({
            'decision_id': decision_id,
            'recommendation_id': str(row.get('recommendation_id') or ''),
            'recommended_action': _recommended_action(row),
            'confidence_score': confidence,
        })
    if token:
        upsert_subsystem_health(
            subsystem='autonomy',
            status='healthy',
            status_message=f'queued {len(queued)} decisions',
            score=1.0 if queued else 0.8,
            payload={'mode': mode, 'queued': len(queued)},
            token=token,
            warehouse_id=warehouse_id,
        )
    return queued


def list_decision_queue(token: str, warehouse_id: str = '', status: str = '') -> list[dict[str, Any]]:
    ensure_autonomous_tables(token, warehouse_id)
    where = f"WHERE status = {sql_quote(status)}" if status else ''
    df = qry(
        f"SELECT * FROM {AUTONOMOUS_DECISIONS_TABLE} {where} ORDER BY created_at DESC LIMIT 200",
        token,
        warehouse_id,
        context='list_decision_queue',
        raise_on_error=False,
    )
    if df is None or df.empty:
        return []
    rows = df.fillna('').to_dict(orient='records')
    for row in rows:
        try:
            row['evidence'] = json.loads(row.get('evidence_json') or '{}')
        except Exception:
            row['evidence'] = {}
    return rows


def review_decision(decision_id: str, new_status: str, *, token: str, warehouse_id: str = '', actor: str = 'system') -> tuple[bool, str]:
    ensure_autonomous_tables(token, warehouse_id)
    current_df = qry(
        f"SELECT status FROM {AUTONOMOUS_DECISIONS_TABLE} WHERE decision_id = {sql_quote(decision_id)} ORDER BY updated_at DESC LIMIT 1",
        token,
        warehouse_id,
        context='review_decision_status',
        raise_on_error=False,
    )
    if current_df is None or current_df.empty:
        return False, 'Decision not found.'
    current = str(current_df.iloc[0].get('status') or '')
    allowed = {'open': {'approved', 'rejected'}, 'approved': {'in_progress', 'rejected'}, 'in_progress': {'applied', 'failed'}}
    if new_status not in allowed.get(current, set()):
        return False, f'Invalid decision transition: {current} -> {new_status}'
    now = _now()
    qry_exec(
        f"UPDATE {AUTONOMOUS_DECISIONS_TABLE} SET status = {sql_quote(new_status)}, updated_at = {sql_quote(now)} WHERE decision_id = {sql_quote(decision_id)}",
        token,
        warehouse_id,
        context='review_decision',
        raise_on_error=False,
    )
    record_event(
        event_type='autonomy_decision_status_changed',
        subsystem='autonomy',
        severity='info',
        message=f'{current} -> {new_status}',
        payload={'actor': actor},
        related_entity_type='decision',
        related_entity_key=decision_id,
        token=token,
        warehouse_id=warehouse_id,
    )
    return True, f'{current} -> {new_status}'


def execute_approved_decisions(token: str, warehouse_id: str = '', mode: str = 'recommend') -> list[dict[str, Any]]:
    policy: AutonomyPolicy = policy_from_mode(mode)
    decisions = list_decision_queue(token, warehouse_id, status='approved')
    results: list[dict[str, Any]] = []
    for decision in decisions:
        recommendation_id = str((decision.get('evidence') or {}).get('recommendation_id') or '')
        if recommendation_id:
            transition_recommendation_status(recommendation_id, 'in_progress', token=token, warehouse_id=warehouse_id, actor='autonomy')
        deliveries = dispatch_decision_channels(decision, auto_jira=policy.auto_jira, auto_slack=policy.auto_slack, token=token, warehouse_id=warehouse_id)
        qry_exec(
            f"UPDATE {AUTONOMOUS_DECISIONS_TABLE} SET status = 'applied', updated_at = {sql_quote(_now())} WHERE decision_id = {sql_quote(str(decision.get('decision_id') or ''))}",
            token,
            warehouse_id,
            context='execute_approved_decisions',
            raise_on_error=False,
        )
        if recommendation_id:
            transition_recommendation_status(recommendation_id, 'applied', token=token, warehouse_id=warehouse_id, actor='autonomy')
        results.append({
            'decision_id': str(decision.get('decision_id') or ''),
            'deliveries': deliveries,
            'recommendation_id': recommendation_id,
        })
    return results


def build_autonomy_control_tower(token: str, warehouse_id: str = '', mode: str = 'recommend') -> dict[str, Any]:
    policy: AutonomyPolicy = policy_from_mode(mode)
    incidents = get_incident_queue_snapshot(token, warehouse_id, limit=50)
    learning = list_learning_recommendations(token, warehouse_id, limit=25)
    recommendations = summarize_recommendation_queue(token, warehouse_id)
    queued = queue_recommendation_actions(token, warehouse_id, mode=mode, limit=25)
    decision_rows = list_decision_queue(token, warehouse_id, status='open')
    actions: list[str] = []
    if incidents.get('has_critical'):
        actions.append('Escalate critical incidents')
    if any(str(item.get('suggested_action') or '') == 'open_incident' for item in learning):
        actions.append('Review persistent failing rules')
    if recommendations.get('open', 0) > 0:
        actions.append('Triage open recommendations')
    if decision_rows:
        actions.append('Approve or reject autonomy decisions')
    return {
        'policy': policy,
        'incidents': incidents,
        'learning': learning,
        'recommendations': recommendations,
        'decision_queue': decision_rows,
        'queued_now': queued,
        'recommended_actions': actions,
    }
