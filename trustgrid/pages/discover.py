"""trustgrid/pages/discover.py
AI discovery hub — Auto-Discovery + Rule Packs in one tabbed surface.
"""
from dash import html
import dash_bootstrap_components as dbc

from trustgrid.tg_components import page_header


def discover_page():
    return html.Div([
        page_header(
            'Discover',
            'Let AI propose rules from your tables and curate reusable rule '
            'packs — all from one hub.',
            eyebrow='Build',
        ),
        dbc.Tabs(
            id='discover-tabs',
            active_tab='tab-auto',
            className='mb-3 discover-tabs',
            children=[
                dbc.Tab(label='🤖 Auto-Discovery', tab_id='tab-auto',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='📦 Rule Packs', tab_id='tab-packs',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
            ],
        ),
        html.Div(id='discover-tab-content'),
    ])
