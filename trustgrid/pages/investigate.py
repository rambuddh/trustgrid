"""trustgrid/pages/investigate.py
Unified investigation workspace — Investigations + Operator Decisions +
Anomaly Detail under one tabbed surface.
"""
from dash import html
import dash_bootstrap_components as dbc

from trustgrid.tg_components import page_header


def investigate_page():
    return html.Div([
        page_header(
            'Investigate',
            'Triage cases, record operator decisions, and drill into specific '
            'anomalies from a single workspace.',
            eyebrow='Govern',
        ),
        dbc.Tabs(
            id='investigate-tabs',
            active_tab='tab-cases',
            className='mb-3 investigate-tabs',
            children=[
                dbc.Tab(label='🕵️ Investigations', tab_id='tab-cases',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='🧠 Decisions', tab_id='tab-decisions',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='🌡️ Anomaly Detail', tab_id='tab-anom-detail',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
            ],
        ),
        html.Div(id='investigate-tab-content'),
    ])
