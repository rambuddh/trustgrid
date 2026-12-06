"""
trustgrid/services/ai_insights_service.py
AI-powered root-cause analysis and self-healing suggestions.
Correlates failures with upstream changes, schema drifts, and pipeline timing.
"""
from __future__ import annotations

import json
from typing import Any

from trustgrid.tg_ai import call_ai, _parse_ai_json, _safe_json_preview
from trustgrid.tg_config import DB_TOKEN_ENV, DATABRICKS_AI_MODE, DATABRICKS_AI_GATEWAY_URL
from trustgrid.tg_db import qry
from trustgrid.tg_config import RUN_RESULTS_TABLE, RULE_METRICS_TABLE, MONITOR_TABLE


def ai_root_cause_analysis(
    table_fqn: str,
    recent_failures: list[dict],
    upstream_tables: list[str],
    freshness_info: dict,
    token: str = "",
    provider: str = "databricks",
    endpoint: str = "",
    databricks_mode: str = "",
    gateway_url: str = "",
) -> dict[str, Any]:
    """
    Given a failing table with context, ask AI to analyze root causes
    and suggest actions.
    """
    context = {
        "failing_table": table_fqn,
        "recent_failures": recent_failures[:10],
        "upstream_tables": upstream_tables[:10],
        "freshness": {
            "staleness_risk": freshness_info.get("staleness_risk", "unknown"),
            "hours_since_refresh": freshness_info.get("hours_since_refresh"),
            "suggested_sla_hour": freshness_info.get("suggested_sla_hour"),
            "refresh_frequency": freshness_info.get("refresh_frequency", "unknown"),
        },
    }

    prompt = f"""
You are TrustGrid, a root-cause analyst for data quality incidents.

Analyze the failing table and its context. Consider:
1. Are failures correlated with late/missing upstream refreshes?
2. Do failure patterns suggest schema drift, data type changes, or source issues?
3. Are there recurring rules failing that might need adjustment rather than data fixes?
4. Is the staleness risk indicating a pipeline delay?

Return ONLY JSON:
{{
  "root_cause_summary": "...",
  "confidence": 0.0-1.0,
  "likely_causes": [
    {{"cause": "...", "evidence": "...", "probability": "high|medium|low"}}
  ],
  "self_healing_suggestions": [
    {{"action": "adjust_rule|fix_pipeline|escalate|ignore", "description": "...", "priority": "high|medium|low"}}
  ],
  "affected_downstream_risk": "high|medium|low|none"
}}

CONTEXT:
{_safe_json_preview(context)}
"""

    raw = call_ai(
        prompt,
        system="You are a data quality root-cause investigator. Be specific and evidence-based.",
        provider=provider,
        endpoint=endpoint,
        databricks_mode=databricks_mode or DATABRICKS_AI_MODE,
        gateway_url=gateway_url or DATABRICKS_AI_GATEWAY_URL,
        api_key=token or DB_TOKEN_ENV or "",
    )

    parsed = _parse_ai_json(raw)
    if isinstance(parsed, dict) and parsed.get("root_cause_summary"):
        parsed["mode"] = "ai"
        return parsed

    # Heuristic fallback
    return _heuristic_root_cause(table_fqn, recent_failures, freshness_info)


def _heuristic_root_cause(table_fqn: str, failures: list[dict], freshness: dict) -> dict:
    causes = []
    suggestions = []

    if freshness.get("staleness_risk") == "high":
        causes.append({
            "cause": "Data staleness — table has not refreshed within its expected window",
            "evidence": f"Hours since last refresh: {freshness.get('hours_since_refresh', '?')}",
            "probability": "high",
        })
        suggestions.append({
            "action": "fix_pipeline",
            "description": "Check the upstream pipeline/job that refreshes this table",
            "priority": "high",
        })

    # Check for repeating rule failures
    if failures:
        rule_counts = {}
        for f in failures:
            rn = f.get("rule_name", "unknown")
            rule_counts[rn] = rule_counts.get(rn, 0) + 1
        chronic = {k: v for k, v in rule_counts.items() if v >= 3}
        if chronic:
            names = ", ".join(list(chronic.keys())[:3])
            causes.append({
                "cause": f"Chronic rule failures: {names}",
                "evidence": f"These rules failed {sum(chronic.values())} times in the recent window",
                "probability": "medium",
            })
            suggestions.append({
                "action": "adjust_rule",
                "description": f"Review whether rules ({names}) are too strict or need parameter adjustment",
                "priority": "medium",
            })

    if not causes:
        causes.append({
            "cause": "No strong pattern detected from available evidence",
            "evidence": "Limited failure context",
            "probability": "low",
        })

    return {
        "root_cause_summary": f"Analysis for {table_fqn}: {len(causes)} potential cause(s) identified via heuristics.",
        "confidence": 0.4,
        "likely_causes": causes,
        "self_healing_suggestions": suggestions,
        "affected_downstream_risk": "medium" if freshness.get("staleness_risk") == "high" else "low",
        "mode": "heuristic",
    }


def suggest_rule_fix(
    rule_spec: dict,
    failure_samples: list[dict],
    trend_data: list[dict],
    token: str = "",
    provider: str = "anthropic",
    api_key: str = "",
    endpoint: str = "",
    databricks_mode: str = "",
    gateway_url: str = "",
) -> dict[str, Any]:
    """
    AI self-healing: given a rule that's failing repeatedly, suggest a fix.

    Returns:
    {
      "fix_type": "adjust_threshold|add_exclusion|rewrite_sql|data_pipeline_fix|retire_rule",
      "suggestion": "plain-English description of the fix",
      "new_params": {...},      # if threshold adjustment — updated params dict
      "new_logic_sql": "...",   # if SQL rewrite
      "confidence": 0.0-1.0,
      "rationale": "..."
    }
    """
    rule_name   = rule_spec.get("rule_name") or rule_spec.get("name", "unknown")
    rule_type   = rule_spec.get("rule_type", "custom_sql")
    logic_sql   = rule_spec.get("logic_sql") or rule_spec.get("rule_expression", "")
    params      = rule_spec.get("params") or rule_spec.get("parameters", {})
    severity    = rule_spec.get("severity", "warning")
    table_fqn   = rule_spec.get("table_fqn", "")
    column_name = rule_spec.get("column_name", "")

    samples_preview = json.dumps(failure_samples[:5], indent=2)
    trend_preview   = json.dumps(trend_data[-7:], indent=2) if trend_data else "[]"

    prompt = f"""A data quality rule is failing repeatedly. Suggest a fix.

Rule: {rule_name}
Type: {rule_type}
Table: {table_fqn}
Column: {column_name}
Severity: {severity}
Logic SQL (failure condition): {logic_sql}
Parameters: {json.dumps(params)}

Sample failed rows (last 5):
{samples_preview}

Failure trend (last 7 days, failed_rows per day):
{trend_preview}

Return ONLY JSON:
{{
  "fix_type": "adjust_threshold|add_exclusion|rewrite_sql|data_pipeline_fix|retire_rule",
  "suggestion": "plain-English description of the recommended fix",
  "new_params": {{}},
  "new_logic_sql": "",
  "confidence": 0.0,
  "rationale": "why this fix addresses the root cause"
}}"""

    raw = call_ai(
        prompt,
        system="You are a data quality rule tuning expert. Be specific. Return only valid JSON.",
        provider=provider,
        api_key=api_key or token or DB_TOKEN_ENV or "",
        endpoint=endpoint,
        databricks_mode=databricks_mode or DATABRICKS_AI_MODE,
        gateway_url=gateway_url or DATABRICKS_AI_GATEWAY_URL,
    )
    parsed = _parse_ai_json(raw)
    if isinstance(parsed, dict) and parsed.get("fix_type"):
        return parsed

    # Heuristic fallback
    return {
        "fix_type": "adjust_threshold",
        "suggestion": (
            f"Rule '{rule_name}' is failing repeatedly. "
            "Review the threshold or accepted values — the data may have changed "
            "since the rule was created."
        ),
        "new_params": {},
        "new_logic_sql": "",
        "confidence": 0.3,
        "rationale": "Heuristic fallback — AI unavailable.",
    }


def explain_failure(
    rule_spec: dict,
    failed_row: dict,
    provider: str = "anthropic",
    api_key: str = "",
    token: str = "",
    endpoint: str = "",
    databricks_mode: str = "",
    gateway_url: str = "",
) -> str:
    """
    Plain-English explanation of why a single row failed a rule.
    Used by the Failed Records page AI Explain button.
    """
    prompt = (
        f"A data quality rule flagged this row.\n\n"
        f"Rule: {rule_spec.get('rule_name', 'unknown')} ({rule_spec.get('rule_type', '')})\n"
        f"Column: {rule_spec.get('column_name', '')}\n"
        f"Failure condition (SQL): {rule_spec.get('logic_sql', '')}\n"
        f"Failed row: {json.dumps(failed_row)}\n\n"
        f"Explain in 3 sentences:\n"
        f"1. Why this row failed the rule.\n"
        f"2. Likely data root cause.\n"
        f"3. Recommended fix (data or rule)."
    )
    result = call_ai(
        prompt,
        system="You are a data quality expert. Be concise and specific.",
        provider=provider,
        api_key=api_key or token or DB_TOKEN_ENV or "",
        endpoint=endpoint,
        databricks_mode=databricks_mode or DATABRICKS_AI_MODE,
        gateway_url=gateway_url or DATABRICKS_AI_GATEWAY_URL,
    )
    return result


def get_recent_failures_for_table(
    table_fqn: str,
    token: str,
    warehouse_id: str = "",
    lookback_days: int = 7,
) -> list[dict]:
    """Get recent failure details for a specific table."""
    safe_fqn = table_fqn.replace("'", "''")
    sql = f"""
    SELECT rule_name, column_name, status, failure_count, metric_date, compute_mode
    FROM {RUN_RESULTS_TABLE}
    WHERE table_fqn = '{safe_fqn}'
      AND status = 'failed'
      AND metric_date >= date_sub(current_date(), {int(lookback_days)})
    ORDER BY metric_date DESC
    LIMIT 20
    """
    df = qry(sql, token, warehouse_id)
    if df.empty:
        return []
    return df.to_dict("records")
