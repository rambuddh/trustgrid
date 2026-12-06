from __future__ import annotations

from typing import Any

from trustgrid.tg_config import (
    DB_HOST,
    DATABRICKS_AI_GATEWAY_MODEL,
    DATABRICKS_AI_GATEWAY_URL,
    DATABRICKS_AI_MODE,
    DATABRICKS_MODEL_ENDPOINT,
    LOCAL_MODE,
    OPENAI_API_KEY,
    ANTHROPIC_API_KEY,
)
from trustgrid.services.runtime_secret_service import resolve_runtime_value, describe_aliases


def compute_readiness(token: str = "", warehouse_id: str = "", ai_provider: str = "databricks", ai_mode: str = "") -> dict[str, Any]:
    resolved_token = resolve_runtime_value(token)
    resolved_warehouse = resolve_runtime_value(warehouse_id)
    provider = str(ai_provider or "databricks").strip().lower()
    mode = str(ai_mode or DATABRICKS_AI_MODE or "serving_endpoint").strip().lower()

    checks = [
        {
            "key": "host",
            "label": "Databricks host",
            "ready": bool(DB_HOST),
            "detail": "Workspace host is required for SQL, UC, and AI integration.",
        },
        {
            "key": "token",
            "label": "Databricks token",
            "ready": bool(resolved_token) or LOCAL_MODE,
            "detail": "Provide via runtime scope variable or deployment secret binding.",
        },
        {
            "key": "warehouse",
            "label": "SQL warehouse",
            "ready": bool(resolved_warehouse) or LOCAL_MODE,
            "detail": "Needed for SQL-based profiling, rule execution, metrics, and readiness tests.",
        },
    ]

    openai_key = resolve_runtime_value("alias:openai_api_key") or OPENAI_API_KEY
    anthropic_key = resolve_runtime_value("alias:anthropic_api_key") or ANTHROPIC_API_KEY
    databricks_token = resolve_runtime_value("alias:databricks_token") or resolved_token

    ai_ready = False
    ai_detail = ""
    if provider == "openai":
        ai_ready = bool(openai_key)
        ai_detail = "OPENAI_API_KEY must be configured."
    elif provider == "anthropic":
        ai_ready = bool(anthropic_key)
        ai_detail = "ANTHROPIC_API_KEY must be configured."
    elif mode == "ai_gateway":
        ai_ready = bool(databricks_token and DATABRICKS_AI_GATEWAY_URL and DATABRICKS_AI_GATEWAY_MODEL)
        ai_detail = "Gateway URL, model, and token are required."
    else:
        ai_ready = bool(databricks_token and DB_HOST and DATABRICKS_MODEL_ENDPOINT)
        ai_detail = "Serving endpoint, host, and token are required."

    checks.extend([
        {
            "key": "ai",
            "label": f"AI provider ({provider}/{mode})",
            "ready": ai_ready or LOCAL_MODE,
            "detail": ai_detail,
        },
        {
            "key": "runtime_aliases",
            "label": "Scope variable registry",
            "ready": True,
            "detail": f"{describe_aliases().get('loaded_count', 0)} alias(es) currently loaded in runtime memory.",
        },
    ])

    ready_count = sum(1 for item in checks if item.get("ready"))
    return {
        "overall_ready": ready_count == len(checks),
        "ready_count": ready_count,
        "total_count": len(checks),
        "checks": checks,
        "summary": "All required dependencies are ready." if ready_count == len(checks) else "Some required dependencies still need setup.",
    }
