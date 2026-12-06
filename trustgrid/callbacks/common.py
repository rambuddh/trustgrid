from __future__ import annotations

from datetime import datetime, timezone
import json
import pandas as pd
from dash import Input, Output, State, html, dash_table, no_update, dcc
import plotly.express as px
import plotly.graph_objects as go
import dash_bootstrap_components as dbc

from trustgrid.tg_ai import (
    ai_author_complex_rule,
    ai_generate_complex_rules,
    ai_review_suggestions,
    ai_review_table_description,
    ai_suggest_rules_for_table,
    ai_answer_qa_question,
)
from trustgrid.tg_pages import (
    ai_mode_page,
    autonomous_ops_page,
    base_rules_page,
    cross_table_rules_page,
    failed_records_page,
    get_started_page,
    home_page,
    mappings_page,
    monitoring_page,
    onboard_page,
    policies_page,
    rca_page,
    review_suggestions_page,
    run_rules_page,
    settings_page,
    suggestions_review_table,
    trends_page,
)


from trustgrid.tg_components import db_error_page, empty_state, kpi_card, run_compute_config_card, ai_access_config_card
from trustgrid.tg_config import (
    DB_TOKEN_ENV, MONITOR_TABLE, RULES_TABLE, get_run_compute_defaults,
    DATABRICKS_AI_GATEWAY_MODEL, DATABRICKS_AI_GATEWAY_URL, DATABRICKS_AI_MODE,
    DATABRICKS_MODEL_ENDPOINT,
    get_config_status,
)
from trustgrid.tg_db import (
    list_sql_warehouses,
    qry,
    qry_exec,
    test_sql_connection,
    uc_columns,
    uc_catalogs,
    uc_schemas,
    uc_table_details,
    uc_tables,
    uc_table_lineage,
    uc_column_lineage,
    list_clusters,
    list_serving_endpoints,
)
from trustgrid.tg_execution import execute_manual_run, run_history, run_scope_options, trend_frames

from trustgrid.tg_profile import build_profile_from_table_details, infer_semantics
from trustgrid.tg_rule_compiler import compile_rule
from trustgrid.tg_validation import validate_rule_spec, validate_suggestion_payload, _normalize_severity, normalize_rule_params
from trustgrid.tg_models import FeedbackEvent, RuleSpec, TableProfile
from trustgrid.tg_rules import (
    RULE_CATEGORIES,
    ai_save_suggestion,
    br_create,
    br_list,
    br_list_with_stats,
    br_set_active,
    br_soft_delete,
    existing_suggestion_keys,
    map_bulk_create,
    map_list,
    map_set_status,
    promote_suggestions,
    monitoring_set_active,
    suggestions_list,
    suggestions_update_status,
    latest_rule_design_history,
    save_rule_design_history,
    validate_rule,
)
from trustgrid.tg_feedback import save_feedback_event_sql



def _safe_str(value):
    return (value or '').replace("'", "''")

def coerce_table_profile(profile_data) -> TableProfile:
    """Accept either the canonical TableProfile payload or the legacy onboard payload.

    Legacy onboard payloads store columns like {name, type, comment} and may include
    sample_rows/detail extras. This helper normalizes them into TableProfile so all
    callbacks can safely consume the same schema.
    """
    if isinstance(profile_data, TableProfile):
        return profile_data
    if not profile_data:
        raise ValueError('Missing profile data')
    if not isinstance(profile_data, dict):
        raise ValueError(f'Unsupported profile payload type: {type(profile_data).__name__}')

    try:
        return TableProfile.model_validate(profile_data)
    except Exception:
        pass

    table_fqn = str(profile_data.get('table_fqn') or profile_data.get('fqn') or '').strip()
    detail = profile_data.get('detail') or {}
    raw_columns = profile_data.get('columns') or detail.get('columns') or []
    row_count = profile_data.get('row_count')
    if row_count is None:
        row_count = detail.get('row_count')
    delta_version = profile_data.get('delta_version')
    if delta_version is None:
        delta_version = detail.get('delta_version') or detail.get('version')

    normalized_columns = []
    for col in raw_columns:
        if isinstance(col, dict):
            name = str(col.get('name', '')).strip()
            data_type = str(
                col.get('data_type')
                or col.get('type')
                or col.get('type_text')
                or col.get('type_name')
                or 'string'
            ).strip()
            semantics = col.get('inferred_semantics') or infer_semantics(name, data_type)
            normalized_columns.append({
                'name': name,
                'data_type': data_type,
                'nullable': bool(col.get('nullable', True)),
                'null_ratio': col.get('null_ratio'),
                'distinct_ratio': col.get('distinct_ratio'),
                'min_value': col.get('min_value'),
                'max_value': col.get('max_value'),
                'top_values': col.get('top_values') or [],
                'sample_values': col.get('sample_values') or [],
                'inferred_semantics': semantics,
                'likely_key': bool(col.get('likely_key', 'identifier' in semantics)),
                'likely_freshness_column': bool(
                    col.get('likely_freshness_column', 'freshness_candidate' in semantics)
                ),
            })

    notes = profile_data.get('notes') or []
    if not notes and profile_data.get('detail'):
        notes = ['Normalized legacy onboard profile payload.']

    normalized = {
        'table_fqn': table_fqn,
        'row_count': row_count,
        'delta_version': delta_version,
        'columns': normalized_columns,
        'partition_columns': profile_data.get('partition_columns') or detail.get('partition_columns') or [],
        'primary_key_columns': profile_data.get('primary_key_columns') or [],
        'lineage_upstream_tables': profile_data.get('lineage_upstream_tables') or [],
        'lineage_downstream_tables': profile_data.get('lineage_downstream_tables') or [],
        'notes': notes,
    }
    return TableProfile.model_validate(normalized)

def _toggle_modal(n_open, n_close, is_open):
    if n_open or n_close:
        return not is_open
    return is_open

def _register_monitoring_only(profile_data, activation_mode, trigger_mode, token, warehouse_id, active_rule_count=0):
    fqn = profile_data['table_fqn']
    parts = fqn.split('.')
    table = parts[-1]
    now = datetime.now(timezone.utc).isoformat()
    sql = f"""
    MERGE INTO {MONITOR_TABLE} t
    USING (SELECT '{_safe_str(fqn)}' AS table_name) n ON t.table_name = n.table_name
    WHEN MATCHED THEN UPDATE SET
      display_name = '{_safe_str(table)}',
      is_monitored = true,
      updated_at = '{now}',
      criticality = 'medium',
      check_frequency = 'event',
      trigger_mode = '{_safe_str(trigger_mode)}',
      activation_mode = '{_safe_str(activation_mode)}',
      active_rule_count = {int(active_rule_count)},
      run_strategy = 'hybrid'
    WHEN NOT MATCHED THEN INSERT
      (table_name, display_name, is_monitored, added_at, updated_at, criticality, check_frequency, trigger_mode, activation_mode, active_rule_count, run_strategy)
      VALUES ('{_safe_str(fqn)}', '{_safe_str(table)}', true, '{now}', '{now}', 'medium', 'event', '{_safe_str(trigger_mode)}', '{_safe_str(activation_mode)}', {int(active_rule_count)}, 'hybrid')
    """
    ok = qry_exec(sql, token or DB_TOKEN_ENV or '', warehouse_id or '', context='register_monitoring_only')
    if ok:
        return dbc.Alert(
            f'Monitoring registered for {fqn} using {trigger_mode} trigger mode and {activation_mode} activation mode.',
            color='success'
        )
    return dbc.Alert(
        'Failed to register monitoring. Check SQL warehouse configuration and permissions.',
        color='danger'
    )

def polished_chart_layout(
    title: str = "",
    height: int = 340,
    yaxis_title: str = "",
    xaxis_title: str = "",
):
    return dict(
        title=dict(
            text=title,
            x=0.01,
            xanchor="left",
            font=dict(size=18, color="#0f172a"),
        ),
        height=height,
        margin=dict(l=28, r=24, t=56, b=32),
        plot_bgcolor="#ffffff",
        paper_bgcolor="rgba(0,0,0,0)",
        hovermode="x unified",
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0.0,
            bgcolor="rgba(0,0,0,0)",
            font=dict(size=13, color="#334155"),
        ),
        xaxis=dict(
            title=xaxis_title,
            showgrid=False,
            zeroline=False,
            showline=False,
            ticks="outside",
            tickfont=dict(size=12, color="#475569"),
            hoverformat="%b %d, %Y %H:%M:%S",
        ),
        yaxis=dict(
            title=yaxis_title,
            showgrid=True,
            gridcolor="rgba(148,163,184,0.16)",
            gridwidth=1,
            zeroline=False,
            showline=False,
            ticks="outside",
            tickfont=dict(size=12, color="#475569"),
            title_font=dict(size=13, color="#334155"),
        ),
        font=dict(family="Inter, Segoe UI, sans-serif", color="#334155"),
    )