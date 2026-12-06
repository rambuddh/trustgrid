from __future__ import annotations

"""
Databricks-friendly validation entrypoint for the modernized QA platform.

Usage inside a notebook cell:
  from trustgrid.qa_full_platform_validation_notebook import run
  result = run(token=dbutils.secrets.get(...), warehouse_id='...')
  display(result['checks'])
"""

from dataclasses import asdict, dataclass
from typing import Any

from trustgrid.domain.autonomy.service import build_autonomy_control_tower, execute_approved_decisions, list_decision_queue
from trustgrid.domain.learning.jobs import build_daily_improvement_plan
from trustgrid.services.ai_task_service import build_operator_brief
from trustgrid.services.recommendation_service import list_recommendations
from trustgrid.services.platform_summary_service import (
    get_automation_center_snapshot,
    get_control_tower_snapshot,
    get_explorer_snapshot,
    get_rule_studio_snapshot,
)


@dataclass(slots=True)
class ValidationCheck:
    name: str
    passed: bool
    detail: str = ''


def _ok(name: str, detail: str = '') -> dict[str, Any]:
    return asdict(ValidationCheck(name=name, passed=True, detail=detail))


def _fail(name: str, detail: str = '') -> dict[str, Any]:
    return asdict(ValidationCheck(name=name, passed=False, detail=detail))


def run(*, token: str, warehouse_id: str = '', mode: str = 'recommend') -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    try:
        tower = get_control_tower_snapshot(token, warehouse_id, mode=mode)
        checks.append(_ok('control_tower_snapshot', f"open_incidents={tower.get('kpis', {}).get('open_incidents', 0)}"))
    except Exception as exc:
        checks.append(_fail('control_tower_snapshot', str(exc)))
        tower = {}

    try:
        explorer = get_explorer_snapshot(token, warehouse_id, search='', layer='')
        checks.append(_ok('explorer_snapshot', f'rows={len(explorer)}'))
    except Exception as exc:
        checks.append(_fail('explorer_snapshot', str(exc)))

    try:
        studio = get_rule_studio_snapshot(token, warehouse_id)
        checks.append(_ok('rule_studio_snapshot', f"templates={studio.get('counts', {}).get('templates', 0)}"))
    except Exception as exc:
        checks.append(_fail('rule_studio_snapshot', str(exc)))

    try:
        auto = get_automation_center_snapshot(token, warehouse_id)
        checks.append(_ok('automation_center_snapshot', f"decision_rows={len(auto.get('decision_rows', []))}"))
    except Exception as exc:
        checks.append(_fail('automation_center_snapshot', str(exc)))

    try:
        autonomy = build_autonomy_control_tower(token, warehouse_id, mode=mode)
        checks.append(_ok('autonomy_control_tower', f"actions={len(autonomy.get('recommended_actions', []))}"))
    except Exception as exc:
        checks.append(_fail('autonomy_control_tower', str(exc)))

    try:
        improvement = build_daily_improvement_plan(token, warehouse_id, limit=10)
        checks.append(_ok('daily_improvement_plan', f"recommendations_created={improvement.get('recommendations_created', 0)}"))
    except Exception as exc:
        checks.append(_fail('daily_improvement_plan', str(exc)))

    try:
        open_recs = list_recommendations(token, warehouse_id, status='open', limit=10)
        brief = build_operator_brief(control_tower=tower, open_incidents=tower.get('incidents_by_table', []), open_recommendations=open_recs, provider='databricks')
        checks.append(_ok('operator_brief_task', f"ok={brief.get('result', {}).get('ok', False)}"))
    except Exception as exc:
        checks.append(_fail('operator_brief_task', str(exc)))

    try:
        queue = list_decision_queue(token, warehouse_id, status='open')
        checks.append(_ok('decision_queue_snapshot', f'rows={len(queue)}'))
    except Exception as exc:
        checks.append(_fail('decision_queue_snapshot', str(exc)))

    try:
        executed = execute_approved_decisions(token, warehouse_id, mode=mode)
        checks.append(_ok('execute_approved_decisions', f'executed={len(executed)}'))
    except Exception as exc:
        checks.append(_fail('execute_approved_decisions', str(exc)))

    passed = all(c['passed'] for c in checks)
    return {'passed': passed, 'checks': checks, 'mode': mode, 'tower': tower}
