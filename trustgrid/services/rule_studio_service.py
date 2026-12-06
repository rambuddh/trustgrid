from __future__ import annotations

import json
from typing import Any

from trustgrid.domain.models import RecommendationModel
from trustgrid.services.framework_registry_service import upsert_rule_instance, upsert_rule_template
from trustgrid.services.recommendation_service import create_recommendation, list_recommendations
from trustgrid.services.state_machine_service import transition_recommendation_status


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except Exception:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _normalized_templates(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for raw in _as_list(parsed.get('templates')):
        if not isinstance(raw, dict):
            continue
        name = str(raw.get('name') or raw.get('rule_name') or raw.get('title') or '').strip()
        rule_type = str(raw.get('rule_type') or raw.get('type') or 'custom_sql').strip() or 'custom_sql'
        description = str(raw.get('description') or raw.get('summary') or '').strip()
        params = raw.get('parameters') or raw.get('params') or {}
        applicability = raw.get('applicability') or {}
        if not isinstance(params, dict):
            params = {}
        if not isinstance(applicability, dict):
            applicability = {'notes': applicability} if applicability else {}
        if not name:
            continue
        rows.append({'name': name, 'rule_type': rule_type, 'description': description, 'parameters': params, 'applicability': applicability, 'column_name': str(raw.get('column_name') or applicability.get('column_name') or '').strip(), 'confidence_score': float(raw.get('confidence_score') or raw.get('confidence') or parsed.get('confidence_score') or 0.0)})
    return rows


def build_rule_pack_recommendations(parsed: dict[str, Any], *, table_fqn: str, layer: str = '') -> list[RecommendationModel]:
    pack_name = str(parsed.get('rule_pack_name') or parsed.get('pack_name') or 'AI rule pack').strip() or 'AI rule pack'
    pack_summary = str(parsed.get('summary') or '').strip()
    rows: list[RecommendationModel] = []
    for template in _normalized_templates(parsed):
        evidence = {'table_fqn': table_fqn, 'rule_pack_name': pack_name, 'layer': layer, 'applicability': template['applicability']}
        payload = {'table_fqn': table_fqn, 'pack_name': pack_name, 'template_name': template['name'], 'rule_type': template['rule_type'], 'description': template['description'], 'parameters': template['parameters'], 'column_name': template['column_name'], 'applicability': template['applicability'], 'layer': layer}
        rows.append(RecommendationModel(recommendation_type='promote_rule_pack', entity_type='table', entity_key=table_fqn, title=template['name'], summary=template['description'] or pack_summary or f'Promote {template["name"]} into the reusable rule framework.', priority='high' if template['confidence_score'] >= 0.8 else 'medium', confidence_score=template['confidence_score'], evidence=evidence, proposed_payload=payload, source='rule_studio_ai'))
    return rows


def persist_rule_pack_recommendations(parsed: dict[str, Any], *, table_fqn: str, token: str, warehouse_id: str = '', layer: str = '') -> list[str]:
    return [create_recommendation(rec, token=token, warehouse_id=warehouse_id) for rec in build_rule_pack_recommendations(parsed, table_fqn=table_fqn, layer=layer)]


def _promotable_rows(rows: list[dict[str, Any]], *, table_fqn: str = '', recommendation_ids: list[str] | None = None) -> list[dict[str, Any]]:
    selected_ids = {str(x).strip() for x in (recommendation_ids or []) if str(x).strip()}
    out: list[dict[str, Any]] = []
    for row in rows:
        rid = str(row.get('recommendation_id') or '').strip()
        if selected_ids and rid not in selected_ids:
            continue
        if table_fqn and str(row.get('entity_key') or '').strip() != str(table_fqn).strip():
            continue
        if str(row.get('recommendation_type') or '').strip() != 'promote_rule_pack':
            continue
        out.append(row)
    return out


def list_rule_pack_recommendations(*, token: str, warehouse_id: str = '', table_fqn: str = '', status: str = 'open', limit: int = 50) -> list[dict[str, Any]]:
    rows = _promotable_rows(list_recommendations(token, warehouse_id, status=status, limit=limit), table_fqn=table_fqn)
    out: list[dict[str, Any]] = []
    for row in rows:
        payload = _as_dict(row.get('proposed_payload_json') or row.get('proposed_payload'))
        evidence = _as_dict(row.get('evidence_json') or row.get('evidence'))
        applicability = _as_dict(payload.get('applicability') or evidence.get('applicability'))
        out.append({'recommendation_id': str(row.get('recommendation_id') or ''), 'title': str(row.get('title') or ''), 'recommendation_type': str(row.get('recommendation_type') or ''), 'priority': str(row.get('priority') or 'medium'), 'confidence_score': float(row.get('confidence_score') or 0.0), 'entity_key': str(row.get('entity_key') or ''), 'pack_name': str(payload.get('pack_name') or evidence.get('rule_pack_name') or ''), 'template_name': str(payload.get('template_name') or row.get('title') or ''), 'rule_type': str(payload.get('rule_type') or ''), 'column_name': str(payload.get('column_name') or applicability.get('column_name') or ''), 'layer': str(payload.get('layer') or evidence.get('layer') or ''), 'domain': str(applicability.get('domain') or ''), 'summary': str(row.get('summary') or ''), 'source': str(row.get('source') or ''), 'applicability': applicability, 'parameters': payload.get('parameters') if isinstance(payload.get('parameters'), dict) else {}})
    return out


def recommendation_detail(row: dict[str, Any] | None) -> dict[str, Any]:
    row = row or {}
    applicability = _as_dict(row.get('applicability'))
    parameters = _as_dict(row.get('parameters'))
    return {'title': str(row.get('title') or row.get('template_name') or 'Recommendation'), 'summary': str(row.get('summary') or 'No summary available.'), 'pack_name': str(row.get('pack_name') or 'AI rule pack'), 'rule_type': str(row.get('rule_type') or 'custom_sql'), 'column_name': str(row.get('column_name') or ''), 'priority': str(row.get('priority') or 'medium'), 'confidence_score': float(row.get('confidence_score') or 0.0), 'layer': str(row.get('layer') or ''), 'domain': str(row.get('domain') or applicability.get('domain') or ''), 'source': str(row.get('source') or 'rule_studio_ai'), 'applicability': applicability, 'parameters': parameters}


def _promote_row(row: dict[str, Any], *, token: str, warehouse_id: str = '', actor: str = 'rule_studio') -> dict[str, str] | None:
    payload = _as_dict(row.get('proposed_payload_json') or row.get('proposed_payload'))
    table_fqn = str(payload.get('table_fqn') or row.get('entity_key') or '').strip()
    template_name = str(payload.get('template_name') or row.get('title') or '').strip()
    if not table_fqn or not template_name:
        return None
    template_id = upsert_rule_template(name=template_name, rule_type=str(payload.get('rule_type') or 'custom_sql'), description=str(payload.get('description') or row.get('summary') or ''), parameters=dict(payload.get('parameters') or {}), ai_generated=True, confidence_score=float(row.get('confidence_score') or 0.0), domain=str((payload.get('applicability') or {}).get('domain') or ''), layer=str(payload.get('layer') or ''), status='approved', source='rule_studio_promotion', token=token, warehouse_id=warehouse_id)
    instance_id = upsert_rule_instance(template_id=template_id, table_fqn=table_fqn, column_name=str(payload.get('column_name') or ''), status='approved', thresholds=dict(payload.get('parameters') or {}), token=token, warehouse_id=warehouse_id)
    recommendation_id = str(row.get('recommendation_id') or '')
    if recommendation_id:
        transition_recommendation_status(recommendation_id, 'approved', token=token, warehouse_id=warehouse_id, actor=actor)
    return {'recommendation_id': recommendation_id, 'template_id': template_id, 'instance_id': instance_id, 'title': str(row.get('title') or template_name)}


def promote_open_rule_pack_recommendations(table_fqn: str, *, token: str, warehouse_id: str = '', actor: str = 'rule_studio') -> list[dict[str, str]]:
    out = []
    for row in _promotable_rows(list_recommendations(token, warehouse_id, status='open', limit=250), table_fqn=table_fqn):
        promoted = _promote_row(row, token=token, warehouse_id=warehouse_id, actor=actor)
        if promoted:
            out.append(promoted)
    return out


def promote_rule_pack_recommendations_by_id(recommendation_ids: list[str], *, token: str, warehouse_id: str = '', actor: str = 'rule_studio') -> list[dict[str, str]]:
    out = []
    for row in _promotable_rows(list_recommendations(token, warehouse_id, status='open', limit=250), recommendation_ids=recommendation_ids):
        promoted = _promote_row(row, token=token, warehouse_id=warehouse_id, actor=actor)
        if promoted:
            out.append(promoted)
    return out
