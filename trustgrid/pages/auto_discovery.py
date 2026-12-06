from __future__ import annotations

from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from .shared import page_header, section_intro, kpi_card, TABLE_STYLE


def auto_discovery_page():
    return html.Div([
        page_header(
            'AI Auto-Discovery',
            'Batch-scan monitored tables. AI proposes new rules. Operator approves; Engineer mode auto-promotes high-confidence ones.',
            eyebrow='AI engineer',
            actions=[
                dbc.Button('Refresh monitored', id='ad2-refresh-btn', color='light', size='sm', className='me-2'),
                dbc.Button('▶ Run discovery cycle', id='ad2-run-btn', color='primary', size='sm'),
            ],
        ),
        section_intro('What this page does',
                      'Pulls all monitored tables (or your selected subset), runs AI suggestions per table, dedupes against existing rules, persists new ones into the recommendation queue.'),
        dbc.Row([
            dbc.Col(html.Div(id='ad2-kpi-tables', children=kpi_card('Tables scanned', '—', '🗂️', 'primary')), md=3),
            dbc.Col(html.Div(id='ad2-kpi-new', children=kpi_card('New suggestions', '—', '✨', 'success')), md=3),
            dbc.Col(html.Div(id='ad2-kpi-dup', children=kpi_card('Duplicates skipped', '—', '⏭️', 'secondary')), md=3),
            dbc.Col(html.Div(id='ad2-kpi-promo', children=kpi_card('Auto-promoted', '—', '🤖', 'warning')), md=3),
        ], className='g-3 mb-3'),
        dbc.Row([
            dbc.Col(html.Div([
                dbc.Label('Tables to scan (leave empty for all monitored)'),
                dcc.Dropdown(id='ad2-table-picker', multi=True, placeholder='Optional table FQNs',
                             options=[]),
            ], className='surface-card'), md=8),
            dbc.Col(html.Div([
                dbc.Checklist(
                    options=[{'label': ' Auto-promote high-confidence', 'value': 'on'}],
                    value=[], id='ad2-auto-promote', switch=True,
                ),
                html.Div('Engineer Mode controls global auto-promote default; this overrides for one cycle.',
                         className='text-muted', style={'fontSize': '11px'}),
            ], className='surface-card h-100'), md=4),
        ], className='g-3 mb-3'),
        html.Div([
            html.Div('Per-table discovery results', className='card-title-sm mb-2'),
            dash_table.DataTable(
                id='ad2-results-grid',
                data=[],
                columns=[
                    {'name': 'Table', 'id': 'table_fqn'},
                    {'name': 'Suggested', 'id': 'suggested_count'},
                    {'name': 'New', 'id': 'new_count'},
                    {'name': 'Duplicate', 'id': 'duplicate_count'},
                    {'name': 'Promoted', 'id': 'promoted_count'},
                    {'name': 'Error', 'id': 'error'},
                ],
                page_size=15,
                sort_action='native',
                style_table={'overflowX': 'auto'},
                **TABLE_STYLE,
            ),
            html.Div(id='ad2-feedback', className='inline-feedback mt-2'),
        ], className='surface-card'),
    ], className='page-fade')
