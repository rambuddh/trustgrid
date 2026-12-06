from __future__ import annotations

from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from .shared import page_header, section_intro, TABLE_STYLE


def rule_packs_page():
    return html.Div([
        page_header(
            'Rule Packs',
            'Versioned, reusable bundles of QA rule templates. Save a new version, compare any two versions, or activate/deactivate a whole pack.',
            eyebrow='Governance',
            actions=[dbc.Button('Refresh', id='rp-refresh-btn', color='light', size='sm')],
        ),
        section_intro('What this page does',
                      'Lists every rule pack with its versions. Click a pack to see its templates. Compare two versions to see added/removed/changed templates.'),
        dbc.Row([
            dbc.Col(html.Div([
                html.Div('Available packs', className='card-title-sm mb-2'),
                dash_table.DataTable(
                    id='rp-grid',
                    data=[], columns=[
                        {'name': 'Pack', 'id': 'pack_name'},
                        {'name': 'Version', 'id': 'version'},
                        {'name': 'Domain', 'id': 'domain'},
                        {'name': 'Layer', 'id': 'layer'},
                        {'name': 'Active', 'id': 'is_active'},
                        {'name': 'Templates', 'id': 'template_count'},
                        {'name': 'Created', 'id': 'created_at'},
                    ],
                    row_selectable='multi',
                    selected_rows=[],
                    page_size=12,
                    style_table={'overflowX': 'auto'},
                    **TABLE_STYLE,
                ),
                html.Div(id='rp-feedback', className='inline-feedback mt-2'),
            ], className='surface-card'), md=12),
        ], className='g-3 mb-3'),
        dbc.Row([
            dbc.Col(html.Div([
                html.Div('Pack templates', className='card-title-sm mb-2'),
                html.Div(id='rp-templates-panel', children='Select a single row to inspect its templates.'),
            ], className='surface-card h-100'), md=6),
            dbc.Col(html.Div([
                html.Div('Version diff', className='card-title-sm mb-2'),
                html.P('Select exactly two rows (same pack, different versions) to view a side-by-side diff.',
                       className='card-copy', style={'fontSize': '12px'}),
                dbc.Button('Compute diff', id='rp-diff-btn', color='primary', size='sm', className='me-2'),
                html.Div(id='rp-diff-panel', className='mt-2'),
            ], className='surface-card h-100'), md=6),
        ], className='g-3'),
    ], className='page-fade')
