
from __future__ import annotations

import json
import os
import re
from typing import Any

import requests


from trustgrid.tg_config import DB_HOST, DB_TOKEN_ENV
from trustgrid.tg_models import RuleSpec, TableProfile, TableDescriptionReview
from trustgrid.tg_profile import profile_summary_text
from trustgrid.tg_rules import br_list


def call_ai(
    prompt: str,
    system: str = '',
    provider: str = 'anthropic',
    model: str = '',
    api_key: str = '',
    endpoint: str = '',
    databricks_mode: str = '',
    gateway_url: str = '',
) -> str:
    from trustgrid.ai.providers import AIRequest, call_ai_text

    return call_ai_text(
        AIRequest(
            prompt=prompt,
            system=system,
            provider=provider,
            model=model,
            api_key=api_key,
            endpoint=endpoint,
            databricks_mode=databricks_mode,
            gateway_url=gateway_url,
        )
    )



def _parse_ai_json(raw: str) -> dict[str, Any]:
    """Extract and parse the first JSON object from an AI response."""
    cleaned = raw.replace('```json', '').replace('```', '').strip()
    start = cleaned.find('{')
    end   = cleaned.rfind('}') + 1
    if start == -1 or end <= start:
        return {'error': raw[:300]}
    try:
        return json.loads(cleaned[start:end])
    except Exception as e:
        return {'error': f'JSON parse: {e}', 'raw': raw[:400]}


def _parse_ai_suggestion_list(raw: str, table_fqn: str) -> list[dict[str, Any]]:
    """
    Parse AI response into a validated list of suggestion dicts.
    Attempts to validate each item against AIRuleSuggestion if the model is available.
    Falls back gracefully on parse errors — never raises.
    """
    parsed = _parse_ai_json(raw)
    raw_items: list[dict] = []
    if isinstance(parsed, dict):
        for key in ('rules', 'suggestions', 'items'):
            if isinstance(parsed.get(key), list):
                raw_items = parsed[key]
                break
        if not raw_items and 'name' in parsed:
            raw_items = [parsed]  # single rule returned as top-level object

    results: list[dict[str, Any]] = []
    try:
        from trustgrid.tg_models import AIRuleSuggestion
        _has_model = True
    except ImportError:
        _has_model = False

    for item in raw_items:
        if not isinstance(item, dict):
            continue
        norm = {
            'rule_name':        item.get('name') or item.get('rule_name', 'ai_rule'),
            'description':      item.get('description', ''),
            'rule_type':        item.get('rule_type', 'not_null'),
            'table_fqn':        table_fqn,
            'column_name':      item.get('column_name') or item.get('column') or '',
            'severity':         _normalize_ai_severity(item.get('severity', 'warning')),
            'tags':             item.get('tags', []),
            'params':           item.get('params', {}),
            'confidence_score': min(1.0, max(0.0, float(item.get('confidence', item.get('confidence_score', 0.75))))),
            'reason':           item.get('reason', 'AI suggested based on profile.'),
            'source':           'ai',
            'logic_sql':        item.get('logic_sql', '') or item.get('predicate_sql', ''),
            'lineage_context':  item.get('lineage_context', ''),
        }
        if _has_model:
            try:
                AIRuleSuggestion(
                    rule_name=norm['rule_name'],
                    table_fqn=norm['table_fqn'],
                    column_name=norm['column_name'],
                    rule_type=norm['rule_type'],
                    severity=norm['severity'],
                    confidence_score=norm['confidence_score'],
                    logic_sql=norm['logic_sql'],
                )
            except Exception as exc:
                import logging
                logging.getLogger('trustgrid').debug('[ai] suggestion validation skip: %s', exc)
        results.append(norm)
    return results

def ai_review_table_description(
    profile: TableProfile,
    business_context: str = "",
    generation_logic: str = "",
    column_relations: str = "",
    examples: str = "",
    prior_history: dict[str, Any] | None = None,
    metadata_context: dict[str, Any] | None = None,
    lineage_summary: dict[str, Any] | None = None,
    provider: str = "databricks",
    model: str = "",
    api_key: str = "",
    endpoint: str = "",
    databricks_mode: str = "",
    gateway_url: str = "",
) -> dict[str, Any]:
    summary = profile_summary_text(profile)
    history_blob = json.dumps(prior_history or {}, indent=2)
    metadata_blob = json.dumps(metadata_context or {}, indent=2)
    lineage_blob = json.dumps(lineage_summary or {}, indent=2)

    prompt = f"""You are reviewing user-provided business context for a Databricks data quality workflow.

Return ONLY JSON with shape:
{{
  "refined_business_context": "...",
  "refined_generation_logic": "...",
  "refined_column_relations": "...",
  "refined_examples": "...",
  "suggested_target_columns": ["..."],
  "readiness_score": 0,
  "readiness_label": "low|medium|high",
  "strengths": ["..."],
  "gaps": ["..."],
  "ai_notes": "..."
}}

PROFILE:
{summary}

USER BUSINESS CONTEXT:
{business_context or "Not provided"}

USER GENERATION LOGIC:
{generation_logic or "Not provided"}

USER COLUMN RELATIONS:
{column_relations or "Not provided"}

USER EXAMPLES:
{examples or "Not provided"}

PRIOR TABLE DESIGN HISTORY:
{history_blob}

UNITY CATALOG METADATA AND SAMPLE ROWS:
{metadata_blob}

LINEAGE SUMMARY:
{lineage_blob}

Use the metadata, sample rows, and lineage only when they improve rule quality and keep the review concise.
Score how ready this description is for generating high-quality complex data quality rules.
Prefer practical, concise, business-aware refinement.
"""
    raw = call_ai(
        prompt,
        system="You are a careful data quality design reviewer. Improve clarity, reduce ambiguity, and identify missing logic before rule generation.",
        provider=provider,
        model=model,
        api_key=api_key,
        endpoint=endpoint,
        databricks_mode=databricks_mode,
        gateway_url=gateway_url,
    )
    parsed = _parse_ai_json(raw)
    if isinstance(parsed, dict) and parsed.get("refined_business_context") is not None:
        return parsed

    score = ai_score_rule_quality(" ".join([
        business_context or "",
        generation_logic or "",
        column_relations or "",
        examples or "",
    ]))
    label = "high" if score >= 75 else "medium" if score >= 45 else "low"
    return TableDescriptionReview(
        table_fqn=profile.table_fqn,
        original_context={
            "business_context": business_context,
            "generation_logic": generation_logic,
            "column_relations": column_relations,
            "examples": examples,
        },
        refined_business_context=business_context or "",
        refined_generation_logic=generation_logic or "",
        refined_column_relations=column_relations or "",
        refined_examples=examples or "",
        suggested_target_columns=[],
        readiness_score=score,
        readiness_label=label,
        strengths=["User provided base context." if any([business_context, generation_logic, column_relations, examples]) else "No strengths detected."],
        gaps=["Add concrete examples and cross-column relations."],
        ai_notes=str(parsed.get("error", raw[:200])) if isinstance(parsed, dict) else raw[:200],
    ).model_dump()

def ai_score_rule_quality(nl: str) -> int:
    score = 0
    if len(nl) > 20:
        score += 20
    if len(nl) > 50:
        score += 15
    if any(w in nl.lower() for w in ['must', 'should', 'never', 'always', 'not', 'valid']):
        score += 20
    if any(w in nl.lower() for w in ['null', 'empty', 'zero', 'negative', 'future', 'past']):
        score += 15
    if re.search(r'\b(greater|less|between|equal|matches|contains)\b', nl.lower()):
        score += 15
    if re.search(r'\b\d+\b', nl):
        score += 10
    if len(nl.split()) >= 8:
        score += 5
    return min(score, 100)


def _heuristic_rule_specs(profile: TableProfile) -> list[RuleSpec]:
    rules: list[RuleSpec] = []
    for col in profile.columns:
        semantics = set(col.inferred_semantics)
        base_tags = sorted(set(list(semantics) + [col.data_type]))
        if col.likely_key or 'identifier' in semantics:
            rules.append(RuleSpec(
                name=f'{col.name}_not_null',
                description=f'{col.name} must never be null',
                rule_type='not_null',
                table_fqn=profile.table_fqn,
                column_name=col.name,
                severity='critical',
                tags=base_tags + ['auto_tagged'],
                generated_by='ai',
            ))
            rules.append(RuleSpec(
                name=f'{col.name}_unique',
                description=f'{col.name} should be unique',
                rule_type='unique',
                table_fqn=profile.table_fqn,
                column_name=col.name,
                severity='critical',
                tags=base_tags + ['auto_tagged'],
                generated_by='ai',
            ))
        if 'freshness_candidate' in semantics or col.likely_freshness_column:
            rules.append(RuleSpec(
                name=f'{col.name}_freshness',
                description=f'{col.name} should not be stale beyond 24 hours',
                rule_type='freshness',
                table_fqn=profile.table_fqn,
                column_name=col.name,
                severity='warning',
                tags=base_tags + ['freshness'],
                params={'max_age_hours': 24},
                generated_by='ai',
            ))
        if (col.data_type or '').lower().startswith(('string', 'varchar', 'char')):
            rules.append(RuleSpec(
                name=f'{col.name}_not_empty',
                description=f'{col.name} should not be empty',
                rule_type='regex',
                table_fqn=profile.table_fqn,
                column_name=col.name,
                severity='warning',
                tags=base_tags + ['string_quality'],
                params={'pattern': r'.*\S.*'},
                generated_by='ai',
            ))
    return rules


def _normalize_rule_key(item: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(item.get('rule_type', '')).strip().lower(),
        str(item.get('column_name', '')).strip().lower(),
        json.dumps(item.get('params', {}) or {}, sort_keys=True),
    )

def _normalize_ai_severity(value: str) -> str:
    v = str(value or "").strip().lower()
    if v in {"critical", "high"}:
        return "critical"
    if v in {"warning", "warn", "medium", "moderate"}:
        return "warning"
    if v in {"info", "low"}:
        return "info"
    return "warning"

def _reusable_rule_suggestions(profile: TableProfile, token: str) -> list[dict[str, Any]]:
    if not token:
        return []
    df = br_list(token)
    if getattr(df, 'empty', True):
        return []
    suggestions: list[dict[str, Any]] = []
    for col in profile.columns:
        semantics = {s.lower() for s in (col.inferred_semantics or [])}
        dtype = (col.data_type or '').lower()
        for _, row in df.iterrows():
            category = str(row.get('category', '') or '').lower()
            expr = str(row.get('rule_expression', '') or '')
            tags = [t.strip() for t in str(row.get('tags', '') or '').split(',') if t.strip()]
            relevant = False
            if category == 'not_null' and (col.likely_key or 'identifier' in semantics):
                relevant = True
            elif category == 'unique' and (col.likely_key or 'identifier' in semantics):
                relevant = True
            elif category == 'regex' and 'string' in dtype:
                relevant = True
            elif category == 'length' and 'string' in dtype:
                relevant = True
            elif category == 'freshness' and ('date' in dtype or 'timestamp' in dtype or col.likely_freshness_column):
                relevant = True
            elif category == 'accepted_values' and 'string' in dtype:
                relevant = True
            if not relevant:
                continue
            suggestions.append({
                'rule_name': f"{col.name}_{category}",
                'rule_description': str(row.get('rule_description', '') or ''),
                'rule_type': category or 'not_null',
                'table_fqn': profile.table_fqn,
                'column_name': col.name,
                'severity': str(row.get('severity', 'warning') or 'warning'),
                'tags': sorted(set(tags + ['reused_base_rule'])),
                'params': {},
                'confidence_score': max(float(row.get('confidence_score', 0.8) or 0.8), 0.8),
                'reason': 'Matched from reusable base rule library.',
                'source': 'base_rule',
                'rule_expression': expr,
            })
    return suggestions


def _merge_without_duplicates(*groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for group in groups:
        for item in group:
            key = _normalize_rule_key(item)
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
    return merged


def ai_suggest_rules_for_table(
    profile: TableProfile = None,
    context: str = '',
    provider: str = 'databricks',
    model: str = '',
    api_key: str = '',
    endpoint: str = '',
    token: str = '',
    databricks_mode: str = '',
    gateway_url: str = '',
    # Add optional kwargs to support service-level calls
    table_fqn: str = '',
    columns: list[dict] = None,
    sample_rows: list[dict] = None,
    table_tags: dict[str, str] = None,
    column_tags: dict[str, list[dict]] = None,
    user_context: str = '',
) -> list[dict[str, Any]]:
    if profile:
        table_fqn = profile.table_fqn
        columns = [{"name": c.name, "type": c.data_type, "comment": ""} for c in profile.columns]
        summary = profile_summary_text(profile)
        heuristic_rules = _heuristic_rule_specs(profile)
        reusable_rules = _reusable_rule_suggestions(profile, token)
    else:
        summary = f"Table: {table_fqn}\nColumns: {json.dumps(columns or [])}\nSample Rows: {json.dumps(sample_rows or [])}"
        heuristic_rules = []
        reusable_rules = []

    context = context or user_context
    table_tags = table_tags or {}
    column_tags = column_tags or {}

    ai_rules: list[dict[str, Any]] = []
    resolved_endpoint = endpoint or os.environ.get('DATABRICKS_MODEL_ENDPOINT', '')
    resolved_gateway = gateway_url or os.environ.get('DATABRICKS_AI_GATEWAY_URL', '')
    can_call = bool(
        api_key
        or os.environ.get('ANTHROPIC_API_KEY')
        or os.environ.get('OPENAI_API_KEY')
        or resolved_endpoint
        or resolved_gateway
    )
    # ── Build lineage context for richer suggestions ──────────────────────
    lineage_context = ""
    try:
        from trustgrid.tg_db import uc_table_lineage
        lin_df = uc_table_lineage(profile.table_fqn, token)
        if lin_df is not None and not lin_df.empty:
            upstream = lin_df[lin_df.get('target_table_full_name', '') == profile.table_fqn]
            if not upstream.empty:
                sources = upstream['source_table_full_name'].dropna().unique().tolist()
                lineage_context = f"Upstream tables feeding this table: {', '.join(sources[:5])}"
    except Exception:
        pass

    if can_call:
        schema_hint = """{
  "rules": [
    {
      "name": "string — snake_case rule name",
      "description": "string — plain-English description",
      "rule_type": "not_null|unique|accepted_values|regex|range|freshness|length|comparison|custom_sql",
      "column_name": "string — exact column name from profile, or empty for table-level",
      "severity": "critical|warning|info",
      "tags": ["list", "of", "tags"],
      "params": {},
      "confidence": 0.0,
      "reason": "string — why this rule matters",
      "logic_sql": "string — SQL predicate expression (failure condition), e.g. col IS NULL",
      "lineage_context": "string — if rule was influenced by upstream tables, note which one"
    }
  ]
}"""
        prompt = f"""You are a senior data quality architect reviewing a Databricks table profile.

Return ONLY valid JSON matching this exact schema:
{schema_hint}

Rules:
- Use only supported rule_type values: not_null, unique, accepted_values, regex, range, freshness, length, comparison, custom_sql
- logic_sql must be a SQL predicate (failure condition), e.g. "col IS NULL", "col NOT IN ('a','b')"
- Prefer high-confidence rules; return fewer but better suggestions
- If lineage context is provided, consider referential integrity rules

PROFILE:
{summary}

BUSINESS CONTEXT:
{context or 'Not provided'}

UNITY CATALOG TABLE TAGS:
{json.dumps(table_tags, indent=2)}

UNITY CATALOG COLUMN TAGS:
{json.dumps(column_tags, indent=2)}

LINEAGE:
{lineage_context or 'None detected'}

Guidelines:
1. If a column is tagged as PII, suggest entropy or masking-validation rules.
2. If data_sensitivity is 'high', prioritize strict integrity rules.
3. If table_tags indicate a specific data_layer (e.g., 'gold'), suggest aggregate or business-logic reconciliation rules.
"""
        raw = call_ai(
            prompt,
            system='You are a precise data quality architect. Return only valid JSON, no prose.',
            provider=provider,
            model=model,
            api_key=api_key,
            endpoint=resolved_endpoint,
            databricks_mode=databricks_mode,
            gateway_url=resolved_gateway,
        )
        ai_rules = _parse_ai_suggestion_list(raw, profile.table_fqn)

    if ai_rules:
        normalized = []
        for item in ai_rules:
            normalized.append({
                'rule_name':        item.get('rule_name', 'ai_rule'),
                'rule_description': item.get('description', ''),
                'rule_type':        item.get('rule_type', 'not_null'),
                'table_fqn':        table_fqn,
                'column_name':      item.get('column_name'),
                'severity':         _normalize_ai_severity(item.get('severity', 'warning')),
                'tags':             item.get('tags', []),
                'params':           item.get('params', {}),
                'confidence_score': float(item.get('confidence_score', 0.75)),
                'reason':           item.get('reason', 'AI suggested based on profile.'),
                'logic_sql':        item.get('logic_sql', ''),
                'lineage_context':  item.get('lineage_context', lineage_context),
                'source':           'ai',
            })
        return _merge_without_duplicates(reusable_rules, normalized)

    return _merge_without_duplicates(reusable_rules, [
        {
            'rule_name': r.name,
            'rule_description': r.description,
            'rule_type': r.rule_type,
            'table_fqn': r.table_fqn,
            'column_name': r.column_name,
            'severity': r.severity,
            'tags': r.tags,
            'params': r.params,
            'confidence_score': 0.82 if r.severity == 'critical' else 0.72,
            'reason': 'Profile-driven heuristic suggestion.',
            'source': 'heuristic',
        }
        for r in heuristic_rules
    ])


def ai_review_suggestions(suggestions: list[dict[str, Any]], profile: TableProfile) -> list[dict[str, Any]]:
    reviewed: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for s in suggestions:
        key = (s.get('rule_name', ''), s.get('column_name', '') or '')
        duplicate = key in seen
        seen.add(key)
        conf = float(s.get('confidence_score', 0.7))
        severity = s.get('severity', 'warning')
        decision = 'approve' if conf >= 0.8 and not duplicate else 'review' if conf >= 0.55 else 'reject'
        reviewed.append({
            **s,
            'decision': decision,
            'confidence': conf,
            'correctness_score': round(conf, 2),
            'ambiguity_score': 0.15 if decision == 'approve' else 0.38,
            'false_positive_risk': 0.12 if severity == 'critical' and conf > 0.8 else 0.25,
            'duplicate_risk': 0.9 if duplicate else 0.1,
            'severity_recommendation': severity,
            'rationale': s.get('reason', 'AI review pass.'),
        })
    return reviewed


def ai_author_complex_rule(
    table_fqn: str,
    target_columns: str = '',
    business_context: str = '',
    generation_logic: str = '',
    column_relations: str = '',
    examples: str = '',
    provider: str = 'databricks',
    model: str = '',
    api_key: str = '',
    endpoint: str = '',
    databricks_mode: str = '',
    gateway_url: str = '',
) -> dict[str, Any]:
    prompt = f"""You are designing one complex data quality rule for a Databricks table.
Return ONLY JSON with shape {{
  "rule_name": "...",
  "rule_description": "...",
  "rule_type": "comparison|custom_sql|accepted_values|regex|range|freshness|not_null|unique|length",
  "column_name": "... or empty for table-level rule",
  "severity": "critical|warning|info",
  "params": {{}},
  "rule_expression": "...",
  "reason": "..."
}}

TABLE:
{table_fqn}

TARGET COLUMNS:
{target_columns or 'Not specified'}

BUSINESS CONTEXT:
{business_context or 'Not provided'}

COLUMN GENERATION LOGIC:
{generation_logic or 'Not provided'}

COLUMN RELATIONS:
{column_relations or 'Not provided'}

GOOD/BAD EXAMPLES:
{examples or 'Not provided'}

Prefer a deterministic SQL-friendly rule where possible. If cross-column logic is required, use custom_sql or comparison.
"""
    raw = call_ai(
        prompt,
        system='You are a careful data quality rule author. Produce one practical rule.',
        provider=provider,
        model=model,
        api_key=api_key,
        endpoint=endpoint,
        databricks_mode=databricks_mode,
        gateway_url=gateway_url
    )
    parsed = _parse_ai_json(raw)
    if isinstance(parsed, dict) and parsed.get("rule_name"):
        return parsed
    return {
        "rule_name": "custom_sql",
        "rule_description": "Draft complex rule generated from authoring context.",
        "rule_type": "custom_sql",
        "column_name": "",
        "severity": "warning",
        "params": {},
        "rule_expression": "",
        "reason": str(parsed.get("error", raw[:200])) if isinstance(parsed, dict) else raw[:200],
    }

def ai_generate_complex_rules(
    table_fqn: str,
    target_columns: list[str] | None = None,
    business_context: str = "",
    generation_logic: str = "",
    column_relations: str = "",
    examples: str = "",
    prior_history: dict[str, Any] | None = None,
    metadata_context: dict[str, Any] | None = None,
    lineage_summary: dict[str, Any] | None = None,
    provider: str = "databricks",
    model: str = "",
    api_key: str = "",
    endpoint: str = "",
    databricks_mode: str = "",
    gateway_url: str = "",
    table_tags: dict[str, str] = None,
    column_tags: dict[str, list[dict]] = None,
) -> list[dict[str, Any]]:
    target_columns = target_columns or []
    prompt = f"""You are designing 1 to 5 complex data quality rules for a Databricks table.

Return ONLY JSON with shape:
{{
  "rules": [
    {{
      "rule_name": "...",
      "rule_description": "...",
      "rule_type": "comparison|custom_sql|accepted_values|regex|range|freshness|not_null|unique|length",
      "column_name": "... or empty for table-level rule",
      "severity": "critical|warning|info",
      "params": {{}},
      "rule_expression": "...",
      "confidence_score": 0.0,
      "reason": "..."
    }}
  ]
}}

TABLE:
{table_fqn}

TARGET COLUMNS:
{", ".join(target_columns) if target_columns else "Not specified"}

BUSINESS CONTEXT:
{business_context or "Not provided"}

COLUMN GENERATION LOGIC:
{generation_logic or "Not provided"}

COLUMN RELATIONS:
{column_relations or "Not provided"}

GOOD/BAD EXAMPLES:
{examples or "Not provided"}

PRIOR HISTORY:
{json.dumps(prior_history or {}, indent=2)}

UNITY CATALOG TABLE TAGS:
{json.dumps(table_tags or {}, indent=2)}

UNITY CATALOG COLUMN TAGS:
{json.dumps(column_tags or {}, indent=2)}

Rules should avoid duplicating already accepted logic unless the new context strengthens or updates it.
Prefer SQL-friendly predicates where possible.
"""
    raw = call_ai(
        prompt,
        system="You are a careful enterprise data quality architect. Generate only practical high-signal rules.",
        provider=provider,
        model=model,
        api_key=api_key,
        endpoint=endpoint,
        databricks_mode=databricks_mode,
        gateway_url=gateway_url
    )
    parsed = _parse_ai_json(raw)
    rules = parsed.get("rules", []) if isinstance(parsed, dict) else []
    if isinstance(rules, list) and rules:
        normalized = []
        for r in rules:
            normalized.append({
                "rule_name": r.get("rule_name", "custom_sql"),
                "rule_description": r.get("rule_description", ""),
                "rule_type": r.get("rule_type", "custom_sql"),
                "column_name": r.get("column_name"),
                "severity": _normalize_ai_severity(r.get("severity", "warning")),
                "params": r.get("params", {}) or {},
                "rule_expression": r.get("rule_expression", ""),
                "confidence_score": float(r.get("confidence_score", 0.7) or 0.7),
                "reason": r.get("reason", "AI-generated complex rule."),
            })
        return normalized

    fallback = ai_author_complex_rule(
        table_fqn=table_fqn,
        target_columns=", ".join(target_columns),
        business_context=business_context,
        generation_logic=generation_logic,
        column_relations=column_relations,
        examples=examples,
        provider=provider,
        model=model,
        api_key=api_key,
        endpoint=endpoint,
    )
    fallback["confidence_score"] = 0.65
    return [fallback]
def _safe_json_preview(data: Any, limit: int = 12000) -> str:
    raw = json.dumps(data, indent=2, default=str)
    return raw[:limit]


def _heuristic_qa_answer(question: str, snapshot: dict[str, Any]) -> dict[str, Any]:
    overview = snapshot.get('overview', {}) or {}
    failing_tables = snapshot.get('top_failing_tables', []) or []
    failing_rules = snapshot.get('top_failing_rules', []) or []
    improvements = snapshot.get('improved_tables', []) or []
    focus_table = snapshot.get('focus_table') or ''
    focus_rule = snapshot.get('focus_rule') or ''
    lines = []
    lines.append(f"I reviewed QA activity for {overview.get('date_from', 'the selected period')} to {overview.get('date_to', 'the selected period')}.")
    lines.append(f"There were {overview.get('runs', 0)} runs, {overview.get('checks', 0)} checks, and {overview.get('failed_checks', 0)} failed checks.")
    if focus_table:
        lines.append(f"Focused table: {focus_table}.")
    if focus_rule:
        lines.append(f"Focused rule: {focus_rule}.")
    if failing_tables:
        top = failing_tables[0]
        lines.append(f"The highest failing table in the window is {top.get('table_fqn')} with {top.get('failed_checks', 0)} failed checks and an average pass rate of {round(float(top.get('avg_pass_rate', 0))*100, 1)}%.")
    if failing_rules:
        top = failing_rules[0]
        lines.append(f"The noisiest rule is {top.get('rule_name')} with {top.get('failed_checks', 0)} failed checks.")
    if improvements:
        best = improvements[0]
        lines.append(f"One improving table is {best.get('table_fqn')} with pass rate moving from {round(float(best.get('prior_pass_rate', 0))*100, 1)}% to {round(float(best.get('current_pass_rate', 0))*100, 1)}%.")
    suspected = []
    if snapshot.get('lineage_summary'):
        lineage = snapshot['lineage_summary']
        if lineage.get('upstream_tables'):
            suspected.append(f"Check upstream tables {', '.join(lineage.get('upstream_tables', [])[:5])} for recent changes flowing into {focus_table or 'the target table'}.")
    if failing_tables and focus_table:
        suspected.append(f"Review whether newly failing checks on {focus_table} cluster around one column family, join, or freshness path.")
    actions = [
        'Inspect the latest failed mappings and compare them with the prior healthy period.',
        'Add or refine cross-table rules where join fallout or duplicate propagation is suspected.',
        'Use AI mode with a focused table and narrower date window for deeper investigation.',
    ]
    return {
        'summary': ' '.join(lines),
        'risk_level': 'high' if int(overview.get('failed_checks', 0)) > 0 else 'low',
        'suspected_causes': suspected,
        'recommended_actions': actions,
        'follow_up_questions': [
            'Which tables worsened versus the prior comparison window?',
            'Which rules improved the most in the selected dates?',
            'Which upstream lineage path is most correlated with the failures?',
        ],
        'raw_mode': 'heuristic',
    }


def ai_answer_qa_question(
    question: str,
    snapshot: dict[str, Any],
    provider: str = 'databricks',
    model: str = '',
    api_key: str = '',
    endpoint: str = '',
    databricks_mode: str = '',
    gateway_url: str = '',
) -> dict[str, Any]:
    question = (question or '').strip()
    if not question:
        return {
            'summary': 'Ask about failing tables, failing rules, improved ones, or what changed in a selected date range.',
            'risk_level': 'info',
            'suspected_causes': [],
            'recommended_actions': [],
            'follow_up_questions': [],
            'raw_mode': 'empty',
        }

    prompt = f'''
You are TrustGrid, an expert Databricks QA engineer.
Answer the user using ONLY the provided QA snapshot.
Be concrete, mention failing tables, failing rules, improving tables, and lineage when relevant.
Do not invent unavailable facts. If evidence is weak, say so.
Return ONLY JSON with shape:
{{
  "summary": "...",
  "risk_level": "low|medium|high|info",
  "suspected_causes": ["..."],
  "recommended_actions": ["..."],
  "follow_up_questions": ["..."]
}}

USER QUESTION:
{question}

QA SNAPSHOT:
{_safe_json_preview(snapshot)}
'''
    raw = call_ai(
        prompt,
        system='You are a lineage-aware data quality investigator. Use only the supplied evidence and be concise but practical.',
        provider=provider,
        model=model,
        api_key=api_key,
        endpoint=endpoint,
        databricks_mode=databricks_mode,
        gateway_url=gateway_url,
    )
    parsed = _parse_ai_json(raw)
    if isinstance(parsed, dict) and parsed.get('summary'):
        parsed['raw_mode'] = 'ai'
        return parsed
    fallback = _heuristic_qa_answer(question, snapshot)
    fallback['ai_error'] = parsed.get('error') if isinstance(parsed, dict) else None
    return fallback
