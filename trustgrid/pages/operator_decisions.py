from __future__ import annotations

from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from .shared import page_header, section_intro, TABLE_STYLE

DECISION_KIND_OPTIONS = [
    {'label': 'Suppress (flaky / known)', 'value': 'suppress'},
    {'label': 'Escalate', 'value': 'escalate'},
    {'label': 'Fix upstream', 'value': 'fix_upstream'},
    {'label': 'Tune threshold', 'value': 'tune_threshold'},
    {'label': 'Reject rule', 'value': 'reject_rule'},
    {'label': 'Approve rule', 'value': 'approve_rule'},
    {'label': 'Dismiss (no action)', 'value': 'dismiss'},
]


def operator_decisions_page():
    return html.Div([
        page_header(
            'Operator Decisions',
            'Closed-loop learning — every resolution feeds auto-suppression, threshold tuning, and priority signals.',
            eyebrow='Learning',
            actions=[dbc.Button('Refresh', id='od-refresh-btn', color='light', size='sm')],
        ),
        section_intro('What this page does',
                      'Record how an incident was resolved. Over time the system surfaces suppress candidates, false-positive rules, tune candidates, and escalation hotspots.'),
        dbc.Row([
            dbc.Col(html.Div([
                html.Div('Record a decision', className='card-title-sm mb-2'),
                dbc.Label('Kind'),
                dcc.Dropdown(id='od-kind', options=DECISION_KIND_OPTIONS, value='dismiss', className='mb-2'),
                dbc.Label('Table FQN'),
                dbc.Input(id='od-table', placeholder='catalog.schema.table', className='mb-2'),
                dbc.Label('Rule name'),
                dbc.Input(id='od-rule', placeholder='null_id_check', className='mb-2'),
                dbc.Label('Reason'),
                dbc.Textarea(id='od-reason', rows=2, placeholder='Why this decision?', className='mb-2'),
                dbc.Button('Record decision', id='od-submit', color='primary', size='sm', className='me-2'),
                html.Div(id='od-feedback', className='inline-feedback mt-2'),
            ], className='surface-card h-100'), md=5),
            dbc.Col(html.Div([
                html.Div('Learning signals (derived)', className='card-title-sm mb-2'),
                html.Div(id='od-signals-panel', children='Refresh to load signals.'),
            ], className='surface-card h-100'), md=7),
        ], className='g-3 mb-3'),
        html.Div([
            html.Div('Recent decisions', className='card-title-sm mb-2'),
            dash_table.DataTable(
                id='od-grid',
                data=[],
                columns=[
                    {'name': 'Kind', 'id': 'decision_kind'},
                    {'name': 'Table', 'id': 'table_fqn'},
                    {'name': 'Rule', 'id': 'rule_name'},
                    {'name': 'Actor', 'id': 'actor'},
                    {'name': 'Reason', 'id': 'reason'},
                    {'name': 'Created', 'id': 'created_at'},
                ],
                page_size=15,
                style_table={'overflowX': 'auto'},
                **TABLE_STYLE,
            ),
        ], className='surface-card'),
    ], className='page-fade')
