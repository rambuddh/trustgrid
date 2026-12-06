from __future__ import annotations

from typing import Any

from trustgrid.services.learning_service import list_learning_recommendations, refresh_learning_state
from trustgrid.services.recommendation_service import create_recommendation
from trustgrid.domain.models import RecommendationModel


def build_daily_improvement_plan(token: str, warehouse_id: str = "", limit: int = 20) -> dict[str, Any]:
    learning_rows = refresh_learning_state(token, warehouse_id, max_instances=limit)
    creates = 0
    for row in learning_rows:
        action = str(row.get("suggested_action") or "observe")
        if action == "observe":
            continue
        create_recommendation(
            RecommendationModel(
                recommendation_type=action,
                entity_type="rule_instance",
                entity_key=str(row.get("instance_id") or ""),
                title=f"{action.replace('_', ' ').title()} — {row.get('rule_name') or 'Rule'}",
                summary=str(row.get("rationale") or ""),
                priority="high" if action == "open_incident" else "medium",
                confidence_score=float(max(row.get("drift_score") or 0.0, row.get("latest_failure_rate") or 0.0)),
                proposed_payload={
                    "table_fqn": row.get("table_fqn"),
                    "column_name": row.get("column_name"),
                    "auto_tuned_thresholds": row.get("auto_tuned_thresholds") or {},
                },
                evidence={
                    "baseline_failure_rate": row.get("baseline_failure_rate"),
                    "latest_failure_rate": row.get("latest_failure_rate"),
                    "noise_score": row.get("noise_score"),
                },
                source="daily_learning_job",
            ),
            token=token,
            warehouse_id=warehouse_id,
        )
        creates += 1
    return {
        "learning_rows": learning_rows,
        "recommendations_created": creates,
    }
