from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from trustgrid.tg_config import ACTIVATION_MODES, RUN_MODE_OPTIONS, SUGGESTION_STATUS_OPTIONS, TRIGGER_MODES, POLICY_FREQUENCY_OPTIONS, EXECUTION_MODE_OPTIONS
from trustgrid.tg_components import (
        admin_runtime_config_card,
        config_status_banner,
        empty_state,
        feature_readiness_card,
        kpi_card,
        page_header,
        section_intro,
    )

TABLE_STYLE = {
    'style_header': {'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700', 'border': '1px solid #E2E8F0', 'fontSize': '12px'},
    'style_cell': {'backgroundColor': '#FFFFFF', 'color': '#334155', 'border': '1px solid #F1F5F9', 'fontSize': '12px', 'padding': '10px 12px', 'whiteSpace': 'normal', 'height': 'auto', 'lineHeight': '1.45', 'maxWidth': '420px'},
    'style_data_conditional': [{'if': {'row_index': 'odd'}, 'backgroundColor': '#F8FAFC'}],
}


def advanced_placeholder(title: str, description: str):
    return html.Div([
        page_header(title, description, eyebrow='Advanced workflow'),
        html.Div([
            html.Div('This area remains available for specialist use, but most teams should start from Base Rules, Mappings, Review Suggestions, and Run Rules.', className='card-copy'),
            dcc.Link('Return to quality control plane', href='/base-rules', className='primary-link-button')
        ], className='surface-card')
    ], className='page-fade')


def suggestions_review_table(rows):
    if not rows:
        return empty_state('No suggestions yet', 'Run AI suggestion generation after profiling a table to review proposed rules and mappings.')
    data = []
    for row in rows:
        data.append({
            'suggestion_id': row.get('suggestion_id', ''),
            'Rule': row.get('rule_name', row.get('name', '')),
            'Column': row.get('column_name', ''),
            'Severity': row.get('severity', 'warning'),
            'Confidence': round(float(row.get('confidence', row.get('confidence_score', 0))) * 100, 0),
            'Validity': row.get('validity_status', row.get('approval_status', 'review')),
            'Decision': row.get('decision', 'review'),
            'Validation': row.get('validation_message', row.get('reason', row.get('rationale', ''))),
            'Tags': ', '.join(row.get('tags', [])) if isinstance(row.get('tags'), list) else str(row.get('tags', '')),
            'Source': row.get('source', ''),
        })
    return dash_table.DataTable(
        id='onboard-review-table',
        data=data,
        columns=[
            {'name': 'suggestion_id', 'id': 'suggestion_id', 'hideable': True},
            {'name': 'Rule', 'id': 'Rule'},
            {'name': 'Column', 'id': 'Column'},
            {'name': 'Severity', 'id': 'Severity'},
            {'name': 'Confidence', 'id': 'Confidence'},
            {'name': 'Validity', 'id': 'Validity'},
            {'name': 'Decision', 'id': 'Decision'},
            {'name': 'Validation', 'id': 'Validation'},
            {'name': 'Tags', 'id': 'Tags'},
            {'name': 'Source', 'id': 'Source'},
        ],
        editable=True,
        row_selectable='multi',
        selected_rows=[],
        page_size=10,
        style_table={'overflowX': 'auto'},
        **TABLE_STYLE,
    )