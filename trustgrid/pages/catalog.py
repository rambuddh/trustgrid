"""trustgrid/pages/catalog.py
Unified catalog page — Rule Studio + Rules (base + cross-table) + Mappings +
Bulk Tag in a single tabbed surface.  Each tab content is rendered lazily by
`trustgrid.callbacks.merged_pages.switch_catalog_tab` so layout cost stays low and
existing per-page Store/Modal IDs remain unique on the live tab.
"""
from dash import html, dcc
import dash_bootstrap_components as dbc

from trustgrid.tg_components import page_header


def catalog_page():
    return html.Div([
        # Store used as a timing bridge: switch_catalog_tab writes here AFTER
        # rendering tab content so data-loading callbacks can depend on it and
        # are guaranteed to fire once the target components exist in the DOM.
        dcc.Store(id='catalog-content-ready', storage_type='memory', data=None),

        page_header(
            'Catalog',
            'Author rules with the AI studio, manage the rule library, '
            'wire rules to tables, and bulk-tag in one place.',
            eyebrow='Build',
        ),
        dbc.Tabs(
            id='catalog-tabs',
            active_tab='tab-explorer',
            className='mb-3 catalog-tabs',
            children=[
                dbc.Tab(label='🔍 Explorer', tab_id='tab-explorer',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='🧪 Rule Studio', tab_id='tab-studio',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='📚 Rules', tab_id='tab-rules',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='🧩 Mappings', tab_id='tab-mappings',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='🏷️ Bulk Tag', tab_id='tab-bulk-tag',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
            ],
        ),
        html.Div(id='catalog-tab-content'),
    ])
