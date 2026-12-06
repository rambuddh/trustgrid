from __future__ import annotations

from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from .shared import page_header, section_intro, TABLE_STYLE


def explorer_page():
    return html.Div([
        dcc.Store(id='explorer-state', storage_type='session', data={}),

        page_header(
            'Dataset Explorer',
            'Browse Unity Catalog, inspect table structure, and hand datasets to the AI QA workflows that keep learning over time.',
            eyebrow='Entity explorer',
        ),

        html.Div([
            section_intro(
                'Live Unity Catalog discovery',
                'Use the active shell to discover catalogs, schemas, and tables. The selected dataset flows into Rule Studio and Run Rules instead of relying on legacy onboarding pages.',
            ),
            dbc.Row([
                dbc.Col([
                    dbc.Label('Catalog'),
                    dcc.Dropdown(id='explorer-catalog-dropdown', options=[], placeholder='Load catalogs', clearable=False),
                ], md=4),
                dbc.Col([
                    dbc.Label('Schema'),
                    dcc.Dropdown(id='explorer-schema-dropdown', options=[], placeholder='Select catalog first', clearable=False),
                ], md=4),
                dbc.Col([
                    dbc.Label('Table'),
                    dcc.Dropdown(id='explorer-table-dropdown', options=[], placeholder='Select schema first', clearable=False),
                ], md=4),
            ], className='g-3'),
            html.Div(id='explorer-uc-status', className='card-copy mt-3'),
        ], className='surface-card explorer-filter-card mb-4'),

        html.Div([
            section_intro(
                'Explore by entity',
                'Search across tables already visible to the platform, then inspect quality coverage and operational context.',
            ),

            dbc.Row([
                dbc.Col([
                    dbc.Label('Catalog / schema / table search'),
                    dbc.InputGroup([
                        dbc.Input(
                            id='explorer-search',
                            type='text',
                            placeholder='customer, orders, gold.sales, main.bronze...',
                        ),
                        dbc.Button('Search', id='explorer-search-btn', color='primary'),
                        dbc.Button('Clear', id='explorer-clear-btn', color='light'),
                        dbc.Button('Refresh', id='explorer-refresh-btn', color='light'),
                    ], className='mb-2'),
                    html.Div(
                        'Selections stay in sync across Live Unity Catalog discovery and Explore by entity. '
                        'Pick a UC table or type a table name here, and the same dataset becomes the working table '
                        'for Rule Studio and Run Rules. Use the action cards in Entity detail to move to the next phase.',
                        className='card-copy',
                    ),
                ], md=8),

                dbc.Col([
                    dbc.Label('Layer'),
                    dcc.Dropdown(
                        id='explorer-layer',
                        options=[
                            {'label': 'Any layer', 'value': ''},
                            {'label': 'Bronze', 'value': 'bronze'},
                            {'label': 'Silver', 'value': 'silver'},
                            {'label': 'Gold', 'value': 'gold'},
                        ],
                        value='',
                        clearable=False,
                        className='explorer-layer-dropdown',
                    ),
                ], md=4),
            ], className='g-3 align-items-end'),
        ], className='surface-card explorer-filter-card mb-4'),

        dbc.Row([
            dbc.Col([
                html.Div([
                    html.Div('Entity list', className='card-title-sm'),
                    html.Div(
                        'Tables currently visible in the platform, with quality and operational context.',
                        className='card-copy mb-3'
                    ),
                    html.Div([
                        dash_table.DataTable(
                            id='explorer-grid',
                            data=[],
                            columns=[
                                {'name': 'Table', 'id': 'table_fqn'},
                                {'name': 'Layer', 'id': 'layer'},
                                {'name': 'Coverage', 'id': 'coverage'},
                                {'name': 'Source', 'id': 'source'},
                                {'name': 'Open incidents', 'id': 'open_incidents'},
                                {'name': 'Recommendations', 'id': 'recommendations'},
                                {'name': 'Last run', 'id': 'last_run'},
                            ],
                            page_size=12,
                            row_selectable='single',
                            selected_rows=[],
                            style_table={
                                'width': '100%',
                                'maxWidth': '100%',
                                'overflowX': 'auto',
                            },
                            style_cell={
                                'textAlign': 'left',
                                'overflow': 'hidden',
                                'textOverflow': 'ellipsis',
                                'whiteSpace': 'nowrap',
                                **TABLE_STYLE.get('style_cell', {}),
                            },
                            style_header=TABLE_STYLE.get('style_header', {}),
                            style_data=TABLE_STYLE.get('style_data', {}),
                            style_data_conditional=TABLE_STYLE.get('style_data_conditional', []),
                            style_header_conditional=TABLE_STYLE.get('style_header_conditional', []),
                            css=TABLE_STYLE.get('css', []),
                        ),
                    ], className='explorer-grid-wrap'),
                ], className='surface-card explorer-entity-card h-100'),
            ], md=7, className='explorer-grid-col'),

            dbc.Col([
                html.Div([
                    html.Div('Entity detail', className='card-title-sm'),
                    html.Div(
                        'Select a dataset to inspect quality context, column details, and the next AI QA actions.',
                        className='card-copy mb-3'
                    ),
                    html.Div(
                        id='explorer-detail-panel',
                        className='explorer-detail-panel',
                        children=html.Div([
                            html.Div('No dataset selected yet.', className='card-title-sm'),
                            html.Div(
                                'Pick a row from the entity list or use the Unity Catalog picker to inspect the dataset and jump into the right workflow.',
                                className='card-copy',
                            ),
                        ]),
                    ),
                    html.Hr(),
                    html.Div([
                        dbc.Button('🤖 Scan this table with AI', id='explorer-scan-ai-btn',
                                   color='primary', size='sm', className='me-2'),
                        dbc.Button('Open in Rule Studio', id='explorer-open-studio-btn',
                                   href='/catalog', color='light', size='sm', outline=True),
                    ], className='mb-2'),
                    html.Div(id='explorer-scan-feedback', className='inline-feedback'),
                    html.Div(id='explorer-scan-results', className='mt-2'),
                ], className='surface-card explorer-detail-card h-100'),
            ], md=5, className='explorer-detail-col'),
        ], className='explorer-main-row explorer-panels-row g-4'),
    ], className='page-fade')