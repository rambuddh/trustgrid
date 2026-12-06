from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from trustgrid.services.incident_service import ensure_autonomous_tables
from trustgrid.tg_config import ALERT_EVENTS_TABLE
from trustgrid.tg_db import qry, qry_exec, json_sql, sql_quote
from trustgrid.services.observability_service import record_event, upsert_subsystem_health


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_delivery_attempt(
    *,
    channel: str,
    action: str,
    status: str,
    payload: dict[str, Any] | None = None,
    external_ref: str = '',
    incident_id: str = '',
    token: str,
    warehouse_id: str = '',
) -> str:
    ensure_autonomous_tables(token, warehouse_id)
    event_id = str(uuid.uuid4())
    qry_exec(
        f"""
        INSERT INTO {ALERT_EVENTS_TABLE}
          (alert_event_id, incident_id, channel, action, status, payload_json, external_ref, created_at, updated_at)
        VALUES
          ({sql_quote(event_id)}, {sql_quote(incident_id)}, {sql_quote(channel)}, {sql_quote(action)}, {sql_quote(status)},
           {json_sql(payload or {})}, {sql_quote(external_ref)}, {sql_quote(_now())}, {sql_quote(_now())})
        """,
        token,
        warehouse_id,
        context='record_delivery_attempt',
        raise_on_error=False,
    )
    try:
        record_event(
            event_type='integration_delivery',
            subsystem='integrations',
            severity='info' if status in {'queued', 'sent', 'linked'} else 'warning',
            message=f'{channel}:{action}:{status}',
            payload=payload or {},
            related_entity_type='incident' if incident_id else 'integration',
            related_entity_key=incident_id,
            token=token,
            warehouse_id=warehouse_id,
        )
        upsert_subsystem_health(
            subsystem='integrations',
            status='healthy' if status in {'queued', 'sent', 'linked'} else 'degraded',
            status_message=f'{channel} {action} {status}',
            score=1.0 if status in {'queued', 'sent', 'linked'} else 0.3,
            payload={'channel': channel, 'action': action, 'status': status},
            token=token,
            warehouse_id=warehouse_id,
        )
    except Exception:
        pass
    return event_id


def dispatch_decision_channels(
    decision: dict[str, Any],
    *,
    auto_jira: bool,
    auto_slack: bool,
    token: str,
    warehouse_id: str = '',
) -> list[dict[str, Any]]:
    deliveries: list[dict[str, Any]] = []
    base_payload = {
        'decision_id': str(decision.get('decision_id') or ''),
        'entity_key': str(decision.get('entity_key') or ''),
        'recommended_action': str(decision.get('recommended_action') or ''),
    }
    if auto_jira:
        ref = f"JIRA-{str(decision.get('decision_id') or '')[:8]}"
        record_delivery_attempt(channel='jira', action='create_ticket', status='queued', payload=base_payload, external_ref=ref, token=token, warehouse_id=warehouse_id)
        deliveries.append({'channel': 'jira', 'status': 'queued', 'external_ref': ref})
    if auto_slack:
        ref = f"SLACK-{str(decision.get('decision_id') or '')[:8]}"
        record_delivery_attempt(channel='slack', action='send_alert', status='queued', payload=base_payload, external_ref=ref, token=token, warehouse_id=warehouse_id)
        deliveries.append({'channel': 'slack', 'status': 'queued', 'external_ref': ref})
    if not deliveries:
        record_delivery_attempt(channel='internal', action='queue_review', status='queued', payload=base_payload, token=token, warehouse_id=warehouse_id)
        deliveries.append({'channel': 'internal', 'status': 'queued', 'external_ref': ''})
    return deliveries


def summarize_delivery_status(token: str, warehouse_id: str = '') -> list[dict[str, Any]]:
    ensure_autonomous_tables(token, warehouse_id)
    df = qry(
        f"SELECT channel, status, COUNT(*) AS c FROM {ALERT_EVENTS_TABLE} GROUP BY channel, status ORDER BY channel, status",
        token,
        warehouse_id,
        context='summarize_delivery_status',
        raise_on_error=False,
    )
    if df is None or df.empty:
        return []
    return df.fillna('').to_dict(orient='records')
