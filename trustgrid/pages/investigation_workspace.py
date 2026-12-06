from __future__ import annotations

from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from .shared import page_header, section_intro, TABLE_STYLE


def investigation_workspace_page():
    return html.Div([
        page_header('Investigation Workspace', 'Single-pane investigation flow for failed records, run history, lineage blast radius, and AI explanation.', eyebrow='Investigate and remediate'),
        dbc.Row([
            dbc.Col(html.Div([
                section_intro('Case selector', 'Pick an incident, failure cluster, or table to begin a focused investigation.'),
                dcc.Dropdown(id='investigation-case-picker', options=[], placeholder='Select incident, table, or failure cluster'),
                dcc.Store(id='investigation-case-meta', data={}),
                html.Div(id='investigation-ai-summary', className='mt-3 card-copy', children='AI summary and likely cause will appear here.'),
            ], className='surface-card h-100'), md=4),
            dbc.Col(html.Div([
                section_intro('Evidence and context', 'This workspace replaces the split across failed records, RCA, and trends.'),
                dbc.Tabs([
                    dbc.Tab([
                        dash_table.DataTable(
                            id='investigation-evidence-grid',
                            data=[], columns=[], page_size=8,
                            row_selectable='single', selected_rows=[],
                            style_table={'overflowX': 'auto'}, **TABLE_STYLE,
                        ),
                        html.Div(id='investigation-evidence-detail',
                                 className='mt-3 surface-subtle p-3',
                                 style={'borderRadius': '10px', 'fontSize': '12px'},
                                 children='Select an evidence row to inspect full detail.'),
                    ], label='Evidence'),
                    dbc.Tab(dash_table.DataTable(id='investigation-timeline-grid', data=[], columns=[], page_size=8, style_table={'overflowX': 'auto'}, **TABLE_STYLE), label='Timeline'),
                    dbc.Tab(html.Div(id='investigation-lineage-panel', className='card-copy p-3', children='Lineage context will appear here.'), label='Lineage'),
                    dbc.Tab(html.Div(id='investigation-actions-panel', className='card-copy p-3', children='Incident and remediation actions will appear here.'), label='Actions'),
                ]),
            ], className='surface-card h-100'), md=8),
        ], className='g-4'),
    ], className='page-fade')
