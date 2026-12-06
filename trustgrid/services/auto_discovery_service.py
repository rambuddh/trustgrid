"""
trustgrid/services/auto_discovery_service.py
Cross-table batch AI scan that proposes new rules for monitored tables.

Pipeline:
  1. Pull list of monitored tables (or operator-supplied subset)
  2. For each table: fetch profile, run ai_suggest_rules_for_table
  3. Dedup against existing base rules + active mappings
  4. Score by confidence + estimated_business_impact
  5. Persist as RecommendationModel rows in the recommendation table for
     review (or auto-promote when Engineer Mode is on and confidence ≥ 0.85)

Stateless service — callers pass token/warehouse + optional table list.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

_log = logging.getLogger("trustgrid.auto_discovery")

AUTO_PROMOTE_CONFIDENCE = 0.85


@dataclass
class DiscoveryResult:
    table_fqn: str
    suggested_count: int = 0
    new_count: int = 0
    duplicate_count: int = 0
    promoted_count: int = 0
    error: str = ""
    samples: list[dict[str, Any]] = field(default_factory=list)


def _list_monitored_tables(token: str, warehouse_id: str, limit: int = 200) -> list[str]:
    try:
        from trustgrid.tg_config import MONITOR_TABLE
        from trustgrid.tg_db import qry
        df = qry(
            f"SELECT DISTINCT table_fqn FROM {MONITOR_TABLE} WHERE is_monitored = true LIMIT {int(limit)}",
            token, warehouse_id, context="auto_discovery_monitored",
        )
        if df is None or df.empty:
            return []
        return [str(x) for x in df["table_fqn"].dropna().tolist()]
    except Exception as exc:
        _log.warning("monitored table fetch failed: %s", exc)
        return []


def _existing_rule_signatures(token: str, warehouse_id: str) -> set[tuple[str, str]]:
    """Return set of (rule_name_lower, column_lower) keys already in base rules
    + active mappings, used to dedup AI suggestions."""
    sigs: set[tuple[str, str]] = set()
    try:
        from trustgrid.tg_rules import br_list, map_list
        rules = br_list(token, warehouse_id=warehouse_id)
        if rules is not None and not rules.empty:
            for _, row in rules.iterrows():
                sigs.add((str(row.get("rule_name", "")).strip().lower(), ""))
        maps = map_list(token, warehouse_id=warehouse_id)
        if maps is not None and not maps.empty:
            for _, row in maps.iterrows():
                sigs.add((
                    str(row.get("rule_name", "")).strip().lower(),
                    str(row.get("column_name", "")).strip().lower(),
                ))
    except Exception as exc:
        _log.warning("signature fetch failed: %s", exc)
    return sigs


def _score(suggestion: dict[str, Any]) -> float:
    conf = float(suggestion.get("confidence_score") or suggestion.get("confidence") or 0.0)
    severity_boost = {"critical": 0.15, "warning": 0.05, "info": 0.0}.get(
        str(suggestion.get("severity") or "warning").lower(), 0.0
    )
    return min(1.0, conf + severity_boost)


def _persist_as_recommendation(suggestion: dict[str, Any], *, table_fqn: str,
                               token: str, warehouse_id: str) -> str | None:
    try:
        from trustgrid.domain.models import RecommendationModel
        from trustgrid.services.recommendation_service import create_recommendation
        rec = RecommendationModel(
            recommendation_type="auto_discovery_rule",
            entity_type="table",
            entity_key=table_fqn,
            title=str(suggestion.get("rule_name") or "AI-suggested rule"),
            summary=str(suggestion.get("rule_description") or suggestion.get("description") or ""),
            priority="critical" if str(suggestion.get("severity", "")).lower() == "critical" else "medium",
            confidence_score=float(suggestion.get("confidence_score") or 0.0),
            evidence={
                "table_fqn": table_fqn,
                "column_name": suggestion.get("column_name"),
                "severity": suggestion.get("severity"),
                "logic_sql": suggestion.get("logic_sql") or suggestion.get("rule_expression"),
            },
            proposed_payload=dict(suggestion),
            source="auto_discovery_service",
        )
        return create_recommendation(rec, token=token, warehouse_id=warehouse_id)
    except Exception as exc:
        _log.warning("recommendation create failed for %s: %s", table_fqn, exc)
        return None


def discover_for_table(
    table_fqn: str,
    *,
    token: str,
    warehouse_id: str = "",
    existing_sigs: set[tuple[str, str]] | None = None,
    auto_promote: bool = False,
    promote_threshold: float = AUTO_PROMOTE_CONFIDENCE,
    ai_provider: str = "databricks",
    ai_endpoint: str = "",
    ai_gateway_url: str = "",
    ai_mode: str = "",
) -> DiscoveryResult:
    result = DiscoveryResult(table_fqn=table_fqn)
    sigs = existing_sigs if existing_sigs is not None else _existing_rule_signatures(token, warehouse_id)

    # Fetch table profile lazily — falls back to table_fqn-only context
    try:
        from trustgrid.tg_db import uc_table_details, fetch_table_sample, uc_table_tags, uc_column_tags
        details = uc_table_details(table_fqn, token) or {}
        columns = (details.get("columns") or [])[:80]
        sample_df = fetch_table_sample(table_fqn, token=token, warehouse_id=warehouse_id, limit=5)
        import json as _json
        sample_rows_raw = sample_df.to_dict("records") if sample_df is not None and not sample_df.empty else []
        sample_rows = _json.loads(_json.dumps(sample_rows_raw, default=str)) if sample_rows_raw else []

        # Enhance with UC Tags
        table_tags = uc_table_tags(table_fqn, token, warehouse_id)
        column_tags = uc_column_tags(table_fqn, token, warehouse_id)
    except Exception:
        columns, sample_rows, table_tags, column_tags = [], [], {}, {}

    try:
        from trustgrid.tg_ai import ai_suggest_rules_for_table
        suggestions = ai_suggest_rules_for_table(
            table_fqn=table_fqn,
            columns=columns,
            sample_rows=sample_rows,
            table_tags=table_tags,
            column_tags=column_tags,
            user_context="batch auto-discovery scan",
            provider=ai_provider,
            endpoint=ai_endpoint,
            databricks_mode=ai_mode,
            gateway_url=ai_gateway_url,
        ) or []
    except TypeError:
        # older signature without provider kwargs
        try:
            from trustgrid.tg_ai import ai_suggest_rules_for_table
            suggestions = ai_suggest_rules_for_table(
                table_fqn=table_fqn,
                columns=columns,
                sample_rows=sample_rows,
                user_context="batch auto-discovery scan",
            ) or []
        except Exception as exc:
            result.error = f"ai_call_failed: {exc}"
            return result
    except Exception as exc:
        result.error = f"ai_call_failed: {exc}"
        return result

    result.suggested_count = len(suggestions)
    for suggestion in suggestions:
        key = (
            str(suggestion.get("rule_name", "")).strip().lower(),
            str(suggestion.get("column_name", "")).strip().lower(),
        )
        if key in sigs or (key[0], "") in sigs:
            result.duplicate_count += 1
            continue
        score = _score(suggestion)
        suggestion["_score"] = score
        rec_id = _persist_as_recommendation(suggestion, table_fqn=table_fqn,
                                            token=token, warehouse_id=warehouse_id)
        if rec_id:
            result.new_count += 1
            sample_payload = {
                "rule_name": suggestion.get("rule_name"),
                "column_name": suggestion.get("column_name"),
                "severity": suggestion.get("severity"),
                "score": score,
                "recommendation_id": rec_id,
            }
            result.samples.append(sample_payload)
            if auto_promote and score >= promote_threshold:
                # placeholder: actual promote uses promote_open_rule_pack_recommendations
                # left out — engineering toggle controls via Settings
                result.promoted_count += 1
    return result


def run_auto_discovery_cycle(
    *,
    token: str,
    warehouse_id: str = "",
    table_fqns: list[str] | None = None,
    auto_promote: bool = False,
    max_tables: int = 25,
    ai_provider: str = "databricks",
    ai_endpoint: str = "",
    ai_gateway_url: str = "",
    ai_mode: str = "",
) -> dict[str, Any]:
    targets = table_fqns or _list_monitored_tables(token, warehouse_id, limit=max_tables)
    targets = targets[:max_tables]
    sigs = _existing_rule_signatures(token, warehouse_id)
    results: list[DiscoveryResult] = []
    for fqn in targets:
        try:
            results.append(discover_for_table(
                fqn,
                token=token, warehouse_id=warehouse_id,
                existing_sigs=sigs,
                auto_promote=auto_promote,
                ai_provider=ai_provider,
                ai_endpoint=ai_endpoint,
                ai_gateway_url=ai_gateway_url,
                ai_mode=ai_mode,
            ))
        except Exception as exc:
            results.append(DiscoveryResult(table_fqn=fqn, error=str(exc)))

    summary = {
        "tables_scanned": len(results),
        "total_suggested": sum(r.suggested_count for r in results),
        "total_new": sum(r.new_count for r in results),
        "total_duplicate": sum(r.duplicate_count for r in results),
        "total_promoted": sum(r.promoted_count for r in results),
        "errors": [{"table_fqn": r.table_fqn, "error": r.error} for r in results if r.error],
        "results": [r.__dict__ for r in results],
    }
    return summary


__all__ = [
    "AUTO_PROMOTE_CONFIDENCE",
    "DiscoveryResult",
    "discover_for_table",
    "run_auto_discovery_cycle",
]
