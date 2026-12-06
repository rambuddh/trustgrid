"""trustgrid/pages/monitor.py
Unified monitor page — Run Rules + Control Tower + Trends + Anomalies +
Failed Records on one tabbed workspace.
"""
from dash import html
import dash_bootstrap_components as dbc

from trustgrid.tg_components import page_header


def monitor_page():
    return html.Div([
        page_header(
            'Monitor',
            'Trigger runs, watch the control tower, inspect trends, anomalies, '
            'and failed records — all from one console.',
            eyebrow='Operate',
        ),
        dbc.Tabs(
            id='monitor-tabs',
            active_tab='tab-control-tower',
            className='mb-3 monitor-tabs',
            children=[
                dbc.Tab(label='🎛️ Control Tower', tab_id='tab-control-tower',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='📋 Monitored Tables', tab_id='tab-monitoring',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='▶️ Run Rules', tab_id='tab-run',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='📈 Trends', tab_id='tab-trends',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='🌡️ Anomalies', tab_id='tab-anomalies',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
                dbc.Tab(label='🔍 Failed Records', tab_id='tab-failed',
                        label_style={'fontWeight': '700', 'fontSize': '13px'}),
            ],
        ),
        html.Div(id='monitor-tab-content'),
    ])
