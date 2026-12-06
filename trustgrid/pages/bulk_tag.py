from __future__ import annotations

from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from .shared import page_header, section_intro, TABLE_STYLE


def bulk_tag_page():
    return html.Div([
        page_header(
            'Bulk Tag — apply rules to many tables',
            'Pick a rule, pick tables, pick a column or column-pattern. We resolve columns + insert mappings in bulk.',
            eyebrow='Reusable rule library',
            actions=[dbc.Button('Refresh rules', id='bt-refresh-btn', color='light', size='sm')],
        ),
        section_intro('What this page does',
                      'Drives map_bulk_create across many table×column pairs in one click. Use a literal column name (e.g. customer_id) or a regex pattern (e.g. .*_id$). Duplicates are skipped automatically.'),
        dbc.Row([
            dbc.Col(html.Div([
                dbc.Label('Rule'),
                dcc.Dropdown(id='bt-rule-picker', options=[], placeholder='Pick a base rule'),
                html.Div(id='bt-rule-meta', className='text-muted',
                         style={'fontSize': '11px', 'marginTop': '4px'}),
            ], className='surface-card'), md=4),
            dbc.Col(html.Div([
                dbc.Label('Tables (FQN, multi-select)'),
                dcc.Dropdown(id='bt-table-picker', options=[], multi=True,
                             placeholder='Search monitored tables…'),
            ], className='surface-card h-100'), md=5),
            dbc.Col(html.Div([
                dbc.Label('Column (literal or regex)'),
                dbc.Input(id='bt-column-pattern', placeholder='e.g. customer_id  or  .*_id$'),
                dbc.Checklist(
                    options=[{'label': ' Treat as regex', 'value': 'regex'}],
                    value=[], id='bt-regex-toggle', switch=True,
                    className='mt-2',
                ),
            ], className='surface-card h-100'), md=3),
        ], className='g-3 mb-3'),
        dbc.Row([
            dbc.Col(dbc.Button('Preview matches', id='bt-preview-btn', color='secondary', className='me-2'),
                    width='auto'),
            dbc.Col(dbc.Button('Apply mappings', id='bt-apply-btn', color='primary', disabled=True),
                    width='auto'),
            dbc.Col(html.Div(id='bt-feedback', className='inline-feedback'), width=True),
        ], className='g-2 align-items-center mb-3'),
        html.Div([
            html.Div('Resolved column matches', className='card-title-sm mb-2'),
            dash_table.DataTable(
                id='bt-preview-grid',
                data=[],
                columns=[
                    {'name': 'Table FQN', 'id': 'table_fqn'},
                    {'name': 'Catalog', 'id': 'catalog_name'},
                    {'name': 'Schema', 'id': 'schema_name'},
                    {'name': 'Table', 'id': 'table_name'},
                    {'name': 'Column', 'id': 'column_name'},
                    {'name': 'Status', 'id': 'status'},
                ],
                page_size=15,
                style_table={'overflowX': 'auto'},
                **TABLE_STYLE,
            ),
            dcc.Store(id='bt-preview-store', data=[]),
        ], className='surface-card'),
    ], className='page-fade')
