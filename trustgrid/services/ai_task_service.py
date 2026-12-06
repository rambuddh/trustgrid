from __future__ import annotations

from dataclasses import asdict
from typing import Any, Callable

from trustgrid.ai.tasks import (
    AITaskResult,
    AITaskSpec,
    build_incident_summary_task,
    build_mapping_suggestion_task,
    build_remediation_task,
    build_rule_pack_task,
    build_table_description_review_task,
    build_threshold_tuning_task,
    run_ai_task,
)
from trustgrid.services.observability_service import record_event, upsert_subsystem_health

TaskBuilder = Callable[..., AITaskSpec]

TASK_BUILDERS: dict[str, TaskBuilder] = {
    'propose_rule_pack': build_rule_pack_task,
    'summarize_incident_cluster': build_incident_summary_task,
    'recommend_threshold_tuning': build_threshold_tuning_task,
    'suggest_rule_mappings': build_mapping_suggestion_task,
    'draft_remediation': build_remediation_task,
    'review_table_description': build_table_description_review_task,
}


def build_task(task_name: str, **payload: Any) -> AITaskSpec:
    builder = TASK_BUILDERS.get(str(task_name or '').strip())
    if not builder:
        raise ValueError(f'Unknown AI task: {task_name}')
    return builder(**payload)


def execute_task(
    task_name: str,
    *,
    token: str = '',
    warehouse_id: str = '',
    related_entity_type: str = '',
    related_entity_key: str = '',
    ai_provider: str = '',
    ai_endpoint: str = '',
    ai_gateway_url: str = '',
    ai_mode: str = '',
    **payload,
):
    spec = build_task(task_name, **payload)

    if ai_provider:
        spec.provider = ai_provider

    resolved_provider = str(ai_provider or getattr(spec, 'provider', '') or '').strip().lower()

    if resolved_provider == 'databricks' and token and not getattr(spec, 'api_key', ''):
        spec.api_key = token

    if ai_endpoint and not getattr(spec, 'endpoint', ''):
        spec.endpoint = ai_endpoint

    if ai_gateway_url and not getattr(spec, 'gateway_url', ''):
        spec.gateway_url = ai_gateway_url

    if ai_mode and not getattr(spec, 'databricks_mode', ''):
        spec.databricks_mode = ai_mode

    result = run_ai_task(spec)

    if token:
        try:
            record_event(
                event_type='ai_task_executed',
                subsystem='ai',
                severity='info' if result.ok else 'warning',
                message=f'{task_name} executed',
                payload={
                    'task_name': task_name,
                    'confidence_score': result.confidence_score,
                    'ok': result.ok,
                    'parsed_keys': sorted(list(result.parsed.keys())),
                },
                related_entity_type=related_entity_type,
                related_entity_key=related_entity_key,
                token=token,
                warehouse_id=warehouse_id,
            )
            upsert_subsystem_health(
                subsystem='ai',
                status='healthy' if result.ok else 'degraded',
                status_message=f'{task_name}: {"ok" if result.ok else "error"}',
                score=result.confidence_score if result.ok else 0.25,
                payload={'task_name': task_name, 'result_ok': result.ok},
                token=token,
                warehouse_id=warehouse_id,
            )
        except Exception:
            pass

    return result


def build_operator_brief(
    *,
    control_tower: dict[str, Any],
    open_incidents: list[dict[str, Any]],
    open_recommendations: list[dict[str, Any]],
    provider: str = 'databricks',
    token: str = '',
    warehouse_id: str = '',
) -> dict[str, Any]:
    prompt = (
        'Return JSON with keys summary, priorities, next_actions, confidence_score. '\
        'Use the operational snapshot to draft an operator briefing.\n\n'
        f'CONTROL_TOWER={control_tower}\n\n'
        f'OPEN_INCIDENTS={open_incidents[:10]}\n\n'
        f'OPEN_RECOMMENDATIONS={open_recommendations[:10]}'
    )
    spec = AITaskSpec(
        task_name='operator_briefing',
        provider=provider,
        system='You are an operator-grade AI assistant for enterprise data quality control towers.',
        prompt=prompt,
        expected_schema={'summary': 'str', 'next_actions': 'list'},
    )
    result = run_ai_task(spec)
    return {
        'task': asdict(spec),
        'result': asdict(result),
    }
