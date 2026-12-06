from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from trustgrid.tg_config import AI_RECOMMENDATIONS_TABLE, AI_TABLE_PROFILE_TABLE
from trustgrid.tg_db import (
    qry, qry_exec, sql_quote, sql_float, json_sql,
    uc_table_lineage, uc_column_lineage, uc_table_tags, uc_column_tags
)
from trustgrid.tg_rule_compiler import derive_logic_sql
from trustgrid.tg_validation import validate_sql_logic
from trustgrid.services.framework_registry_service import persist_ai_recommendation_assets


def _sanitize(value: str) -> str:
    return (value or "").replace("'", "''")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def rewrite_user_rule_intent(
    profile: dict[str, Any],
    business_context: str = "",
    generation_logic: str = "",
    column_relations: str = "",
    examples: str = "",
) -> dict[str, Any]:
    columns = [str(c.get('column_name') or c.get('name') or '') for c in profile.get('columns', []) if str(c.get('column_name') or c.get('name') or '')]
    target_columns: list[str] = []
    free_text = "\n".join(x for x in [business_context, generation_logic, column_relations, examples] if str(x or '').strip())
    lower_text = free_text.lower()
    for col in columns:
        if col and col.lower() in lower_text and col not in target_columns:
            target_columns.append(col)
    inferred_family = 'custom_sql'
    if 'never null' in lower_text or 'not null' in lower_text:
        inferred_family = 'not_null'
    elif 'only one' in lower_text or 'single' in lower_text or 'one-to-one' in lower_text:
        inferred_family = 'one_to_one_mapping'
    elif 'unique' in lower_text or 'duplicate' in lower_text:
        inferred_family = 'unique'
    elif 'fresh' in lower_text or 'recent' in lower_text:
        inferred_family = 'freshness'
    return {
        'table_fqn': profile.get('table_fqn', ''),
        'rewritten_prompt': (
            f"Design reusable {inferred_family} quality rules for {profile.get('table_fqn', '')}. "
            f"Target columns: {', '.join(target_columns) or 'infer from metadata'}. "
            f"Business intent: {business_context or 'not provided'}. "
            f"Generation notes: {generation_logic or 'not provided'}. "
            f"Relations: {column_relations or 'not provided'}. Examples: {examples or 'not provided'}."
        ),
        'inferred_family': inferred_family,
        'target_columns': target_columns,
        'lineage_enabled': True,
    }


def lineage_rule_hints(table_fqn: str, token: str, warehouse_id: str = '') -> dict[str, Any]:
    upstream_tables: list[str] = []
    downstream_tables: list[str] = []
    cross_table_candidates: list[dict[str, Any]] = []
    tl = uc_table_lineage(table_fqn, token, warehouse_id)
    cl = uc_column_lineage(table_fqn, token, warehouse_id)
    if tl is not None and not tl.empty:
        upstream_tables = [x for x in tl.get('source_table_full_name', pd.Series(dtype=str)).dropna().astype(str).unique().tolist() if x and x != table_fqn][:8]
        downstream_tables = [x for x in tl.get('target_table_full_name', pd.Series(dtype=str)).dropna().astype(str).unique().tolist() if x and x != table_fqn][:8]
    if cl is not None and not cl.empty:
        for _, row in cl.head(20).iterrows():
            src_col = str(row.get('source_column_name') or '')
            tgt_col = str(row.get('target_column_name') or '')
            src_tbl = str(row.get('source_table_full_name') or '')
            tgt_tbl = str(row.get('target_table_full_name') or '')
            if src_col and tgt_col and src_tbl and tgt_tbl:
                cross_table_candidates.append({
                    'source_table': src_tbl,
                    'source_column': src_col,
                    'target_table': tgt_tbl,
                    'target_column': tgt_col,
                    'suggested_family': 'lineage_consistency',
                })
    return {
        'upstream_tables': upstream_tables,
        'downstream_tables': downstream_tables,
        'cross_table_candidates': cross_table_candidates,
    }


def enrich_generated_rule(rule: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    params = dict(rule.get('params') or {})
    pk_columns = profile.get('primary_key_columns') or params.get('pk_columns') or []
    params['pk_columns'] = pk_columns
    family = str(rule.get('rule_family') or params.get('rule_family') or rule.get('rule_type') or 'custom_sql')
    params.setdefault('rule_family', family)
    enriched = dict(rule)
    enriched['params'] = params
    enriched['rule_family'] = family
    enriched['logic_sql'] = derive_logic_sql({
        'table_fqn': profile.get('table_fqn', ''),
        'column_name': rule.get('column_name') or '',
        'rule_type': rule.get('rule_type') or family,
        'category': family if family in {'not_null','unique','accepted_values','regex','range','freshness','comparison','custom_sql'} else 'custom_sql',
        'rule_expression': rule.get('rule_expression') or '',
        'parameters': params,
    })
    if not enriched.get('rule_expression'):
        enriched['rule_expression'] = enriched['logic_sql']
    return enriched


def _series_stats(df: pd.DataFrame, col: str) -> dict[str, Any]:
    s = pd.to_numeric(df[col], errors='coerce')
    if s.notna().sum() == 0:
        return {}
    q = s.quantile([0.05, 0.5, 0.95]).to_dict()
    return {
        'nonnull_count': int(s.notna().sum()),
        'min': float(s.min()),
        'max': float(s.max()),
        'p05': float(q.get(0.05, s.min())),
        'median': float(q.get(0.5, s.median())),
        'p95': float(q.get(0.95, s.max())),
        'mean': float(s.mean()),
        'stddev': float(s.std(ddof=0) or 0.0),
    }


def build_table_profile(table_fqn: str, token: str, warehouse_id: str = '', sample_rows: int = 1000) -> dict[str, Any]:
    from trustgrid.tg_db import discover_primary_keys
    sample_limit = max(100, min(int(sample_rows or 1000), 2000))
    sample_df = qry(f"SELECT * FROM {table_fqn} LIMIT {sample_limit}", token, warehouse_id, context='ai_profile_sample')
    count_df = qry(f"SELECT COUNT(*) AS row_count FROM {table_fqn}", token, warehouse_id, context='ai_profile_count')
    row_count = int(count_df.iloc[0]['row_count']) if count_df is not None and not count_df.empty and 'row_count' in count_df.columns else None
    profile = {
        'table_fqn': table_fqn,
        'sample_rows': int(len(sample_df.index)) if sample_df is not None else 0,
        'column_count': int(len(sample_df.columns)) if sample_df is not None else 0,
        'row_count': row_count,
        'profiling_strategy': 'sql_aggregates_plus_sample',
        'generated_at': _now_iso(),
        'columns': [],
        'candidate_primary_keys': [],
        'primary_key_columns': discover_primary_keys(table_fqn, token, warehouse_id),
        'table_tags': uc_table_tags(table_fqn, token, warehouse_id),
        'column_tags': uc_column_tags(table_fqn, token, warehouse_id),
    }
    lineage = lineage_rule_hints(table_fqn, token, warehouse_id)
    profile['lineage_upstream_tables'] = lineage['upstream_tables']
    profile['lineage_downstream_tables'] = lineage['downstream_tables']
    if sample_df is None or sample_df.empty:
        return profile

    for col in sample_df.columns:
        stats_sql = f"SELECT AVG(CASE WHEN `{col}` IS NULL THEN 1.0 ELSE 0.0 END) AS null_rate, COUNT(DISTINCT `{col}`) AS distinct_count FROM {table_fqn}"
        stats_df = qry(stats_sql, token, warehouse_id, context='ai_profile_column_stats')
        ser = sample_df[col]
        distinct_count = int(stats_df.iloc[0]['distinct_count']) if stats_df is not None and not stats_df.empty and 'distinct_count' in stats_df.columns else int(ser.nunique(dropna=True))
        null_rate = float(stats_df.iloc[0]['null_rate']) if stats_df is not None and not stats_df.empty and 'null_rate' in stats_df.columns and stats_df.iloc[0]['null_rate'] is not None else float(ser.isna().mean())
        denom = max(int(row_count or len(sample_df.index) or 1), 1)
        col_profile = {
            'column_name': str(col),
            'dtype': str(ser.dtype),
            'null_rate': null_rate,
            'distinct_count': distinct_count,
            'distinct_ratio': float(distinct_count / denom),
            'sample_values': [str(x) for x in ser.dropna().astype(str).head(5).tolist()],
        }
        if pd.api.types.is_numeric_dtype(ser):
            col_profile['numeric_stats'] = _series_stats(sample_df, col)
        if col_profile['null_rate'] == 0 and col_profile['distinct_ratio'] >= 0.98:
            profile['candidate_primary_keys'].append(str(col))
        profile['columns'].append(col_profile)
    if not profile['primary_key_columns']:
        profile['primary_key_columns'] = profile['candidate_primary_keys'][:3]
    return profile


def recommend_rules_from_profile(profile: dict[str, Any]) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []
    table_fqn = profile.get('table_fqn', '')
    pk_cols = profile.get('primary_key_columns') or profile.get('candidate_primary_keys') or []
    for col in profile.get('primary_key_columns', []) or profile.get('candidate_primary_keys', []):
        recs.append(enrich_generated_rule({
            'rule_name': f'{col} should be unique and never null',
            'rule_type': 'unique',
            'table_fqn': table_fqn,
            'column_name': col,
            'severity': 'critical',
            'complexity': 'basic',
            'confidence': 0.96,
            'explanation': f'{col} appears to behave like an identifier based on sampled uniqueness and null-rate.',
            'params': {'pk_columns': pk_cols, 'rule_family': 'unique'},
            'user_visible_logic': f'Reject rows where {col} is duplicated.',
        }, profile))
        recs.append(enrich_generated_rule({
            'rule_name': f'{col} should never be null',
            'rule_type': 'not_null',
            'table_fqn': table_fqn,
            'column_name': col,
            'severity': 'critical',
            'complexity': 'basic',
            'confidence': 0.96,
            'explanation': f'{col} appears to behave like a primary key.',
            'params': {'pk_columns': pk_cols, 'rule_family': 'not_null'},
        }, profile))
    for c in profile.get('columns', []):
        name = c.get('column_name')
        dtype = str(c.get('dtype', '')).lower()
        null_rate = float(c.get('null_rate', 0.0))
        if null_rate > 0.35:
            recs.append(enrich_generated_rule({
                'rule_name': f'{name} null-rate drift guard',
                'rule_type': 'custom_sql',
                'table_fqn': table_fqn,
                'column_name': name,
                'severity': 'warning',
                'complexity': 'advanced',
                'confidence': 0.82,
                'explanation': f'{name} has a meaningful null footprint. Monitoring shifts in null-rate will catch upstream load regressions.',
                'params': {'pk_columns': pk_cols, 'rule_family': 'not_null'},
            }, profile))
        if 'date' in name.lower() or 'timestamp' in dtype:
            recs.append(enrich_generated_rule({
                'rule_name': f'{name} freshness and future-date guard',
                'rule_type': 'custom_sql',
                'column_name': name,
                'severity': 'warning',
                'complexity': 'basic',
                'confidence': 0.88,
                'params': {'pk_columns': pk_cols, 'predicate_sql': f'SELECT <pk>, `{name}` FROM <table> WHERE `{name}` > current_timestamp()', 'rule_family': 'custom_sql'},
                'explanation': f'{name} looks temporal, so freshness checks and future-date protection are valuable.',
            }, profile))
    deduped = []
    seen = set()
    for rec in recs:
        fingerprint = json.dumps({'rule_type': rec.get('rule_type'), 'column_name': rec.get('column_name'), 'logic_sql': rec.get('logic_sql') or rec.get('rule_expression')}, sort_keys=True)
        key = (rec.get('rule_name'), rec.get('column_name'), fingerprint)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(rec)
    return deduped


def compare_profile_shift(current_profile: dict[str, Any], prior_profile: dict[str, Any]) -> list[dict[str, Any]]:
    prior_cols = {c.get('column_name'): c for c in prior_profile.get('columns', [])}
    shifts = []
    for col in current_profile.get('columns', []):
        name = col.get('column_name')
        prev = prior_cols.get(name)
        if not prev:
            shifts.append({'column_name': name, 'shift_type': 'new_column', 'severity': 'info', 'summary': f'{name} was not present in the previous learned profile.'})
            continue
        null_delta = float(col.get('null_rate', 0.0)) - float(prev.get('null_rate', 0.0))
        distinct_delta = float(col.get('distinct_ratio', 0.0)) - float(prev.get('distinct_ratio', 0.0))
        if abs(null_delta) >= 0.1:
            shifts.append({'column_name': name, 'shift_type': 'null_rate', 'severity': 'warning', 'summary': f'Null-rate for {name} changed by {null_delta:.1%}.', 'delta': null_delta})
        if abs(distinct_delta) >= 0.2:
            shifts.append({'column_name': name, 'shift_type': 'cardinality', 'severity': 'warning', 'summary': f'Distinct-ratio for {name} changed by {distinct_delta:.1%}.', 'delta': distinct_delta})
    if current_profile.get('primary_key_columns') != prior_profile.get('primary_key_columns'):
        shifts.append({'column_name': ','.join(current_profile.get('primary_key_columns', [])), 'shift_type': 'primary_key_hint', 'severity': 'warning', 'summary': 'Learned primary key candidates changed.'})
    return shifts


def save_profile_and_recommendations(table_fqn: str, token: str, warehouse_id: str = '') -> dict[str, Any]:
    now = _now_iso()
    profile = build_table_profile(table_fqn, token, warehouse_id)
    recommendations = [
        r for r in recommend_rules_from_profile(profile)
        if not validate_sql_logic(r.get('logic_sql') or r.get('rule_expression') or '', token=token, warehouse_id=warehouse_id)
    ]
    existing = qry(
        f"SELECT profile_json, profile_version FROM {AI_TABLE_PROFILE_TABLE} WHERE table_fqn = {sql_quote(table_fqn)} ORDER BY updated_at DESC LIMIT 1",
        token,
        warehouse_id,
        context='ai_profile_load',
    )
    prior = {}
    prior_version = 0
    if existing is not None and not existing.empty:
        try:
            prior = json.loads(str(existing.iloc[0].get('profile_json') or '{}'))
        except Exception:
            prior = {}
        try:
            prior_version = int(existing.iloc[0].get('profile_version') or 0)
        except Exception:
            prior_version = 0
    shifts = compare_profile_shift(profile, prior) if prior else []
    profile_row_id = str(uuid.uuid4())
    profile_version = prior_version + 1
    qry_exec(
        f"""
        INSERT INTO {AI_TABLE_PROFILE_TABLE}
          (profile_id, table_fqn, profile_version, profile_json, drift_summary_json, quality_risk_score, updated_at, created_at)
        VALUES
          ({sql_quote(profile_row_id)}, {sql_quote(table_fqn)}, {profile_version}, {json_sql(profile)},
           {json_sql(shifts)}, {int(min(100, 20 + len(shifts) * 10))}, {sql_quote(now)}, {sql_quote(now)})
        """,
        token,
        warehouse_id,
        context='save_ai_profile',
        raise_on_error=False,
    )
    existing_recs = qry(
        f"SELECT rule_name, rule_type, column_name, rule_expression FROM {AI_RECOMMENDATIONS_TABLE} WHERE table_fqn = {sql_quote(table_fqn)}",
        token,
        warehouse_id,
        context='load_ai_recommendation_fingerprints',
    )
    seen = set()
    if existing_recs is not None and not existing_recs.empty:
        for _, row in existing_recs.iterrows():
            seen.add(json.dumps({
                'rule_name': str(row.get('rule_name') or ''),
                'rule_type': str(row.get('rule_type') or ''),
                'column_name': str(row.get('column_name') or ''),
                'rule_expression': str(row.get('rule_expression') or ''),
            }, sort_keys=True))
    persisted = []
    for rec in recommendations:
        fp = json.dumps({
            'rule_name': str(rec.get('rule_name') or ''),
            'rule_type': str(rec.get('rule_type') or ''),
            'column_name': str(rec.get('column_name') or ''),
            'rule_expression': str(rec.get('logic_sql') or rec.get('rule_expression') or ''),
        }, sort_keys=True)
        if fp in seen:
            continue
        seen.add(fp)
        qry_exec(
            f"""
            INSERT INTO {AI_RECOMMENDATIONS_TABLE}
              (recommendation_id, table_fqn, rule_name, rule_type, column_name, rule_expression, explanation, confidence, complexity, recommendation_status, user_feedback, created_at, updated_at)
            VALUES
              ({sql_quote(str(uuid.uuid4()))}, {sql_quote(table_fqn)}, {sql_quote(str(rec.get('rule_name') or ''))}, {sql_quote(str(rec.get('rule_type') or ''))},
               {sql_quote(str(rec.get('column_name') or ''))}, {sql_quote(str(rec.get('logic_sql') or rec.get('rule_expression') or ''))}, {sql_quote(str(rec.get('explanation') or ''))},
               {sql_float(rec.get('confidence') or 0.0)}, {sql_quote(str(rec.get('complexity') or 'basic'))}, 'suggested', '', {sql_quote(now)}, {sql_quote(now)})
            """,
            token,
            warehouse_id,
            context='save_ai_rule_recommendation',
            raise_on_error=False,
        )
        try:
            registry_ids = persist_ai_recommendation_assets(rec, table_fqn=table_fqn, token=token, warehouse_id=warehouse_id)
            rec['template_id'] = registry_ids.get('template_id', '')
            rec['instance_id'] = registry_ids.get('instance_id', '')
        except Exception:
            pass
        persisted.append(rec)
    return {
        'profile': profile,
        'recommendations': recommendations,
        'persisted_recommendations': persisted,
        'shifts': shifts,
        'lineage': lineage_rule_hints(table_fqn, token, warehouse_id),
    }
