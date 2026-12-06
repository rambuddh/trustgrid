from __future__ import annotations

from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from .shared import page_header, section_intro, kpi_card, TABLE_STYLE


SEVERITY_OPTIONS = [
    {'label': 'All severities', 'value': 'all'},
    {'label': 'Critical only', 'value': 'critical'},
    {'label': 'Warning only', 'value': 'warning'},
]

METRIC_OPTIONS = [
    {'label': 'All metrics', 'value': 'all'},
    {'label': 'Failure count spikes', 'value': 'failure_count'},
    {'label': 'Pass-rate drops', 'value': 'pass_rate_drop'},
    {'label': 'Check-count shifts', 'value': 'check_count'},
]


def anomaly_detail_page():
    return html.Div([
        page_header(
            'Anomaly Detection',
            'Z-score scan across pass-rate, failure volume, and check-count. Spot drift the rule engine does not catch.',
            eyebrow='Statistical watch',
            actions=[
                dbc.Button('Refresh', id='ad-refresh-btn', color='primary', size='sm'),
            ],
        ),
        section_intro('What this page does',
                      'Runs `detect_anomalies` over the last 14 days of metrics, filters by severity/metric, ranks by |z-score|, and visualises the top offenders.'),
        dbc.Row([
            dbc.Col(html.Div(id='ad-kpi-total', children=kpi_card('Anomalies found', '—', '📈', 'warning')), md=3),
            dbc.Col(html.Div(id='ad-kpi-critical', children=kpi_card('Critical', '—', '🚨', 'danger')), md=3),
            dbc.Col(html.Div(id='ad-kpi-warning', children=kpi_card('Warning', '—', '⚠️', 'warning')), md=3),
            dbc.Col(html.Div(id='ad-kpi-tables', children=kpi_card('Tables affected', '—', '🗂️', 'secondary')), md=3),
        ], className='g-3 mb-3'),
        dbc.Row([
            dbc.Col(html.Div([
                dbc.Label('Severity'),
                dcc.Dropdown(id='ad-filter-severity', options=SEVERITY_OPTIONS, value='all', clearable=False),
            ], className='surface-card'), md=4),
            dbc.Col(html.Div([
                dbc.Label('Metric kind'),
                dcc.Dropdown(id='ad-filter-metric', options=METRIC_OPTIONS, value='all', clearable=False),
            ], className='surface-card'), md=4),
            dbc.Col(html.Div([
                dbc.Label('Lookback days'),
                dcc.Slider(id='ad-lookback-days', min=3, max=30, step=1, value=14,
                           marks={3: '3', 7: '7', 14: '14', 21: '21', 30: '30'}),
            ], className='surface-card'), md=4),
        ], className='g-3 mb-3'),
        dbc.Row([
            dbc.Col(html.Div([
                html.Div('Z-score distribution (top 10)', className='card-title-sm mb-2'),
                dcc.Graph(id='ad-zscore-chart', config={'displayModeBar': False},
                          style={'height': '320px'}),
            ], className='surface-card'), md=12),
        ], className='g-3 mb-3'),
        html.Div([
            html.Div('Anomaly ledger', className='card-title-sm mb-2'),
            dash_table.DataTable(
                id='ad-grid',
                data=[],
                columns=[
                    {'name': 'Severity', 'id': 'severity'},
                    {'name': 'Metric', 'id': 'metric'},
                    {'name': 'Table', 'id': 'table_fqn'},
                    {'name': 'Current', 'id': 'current_value'},
                    {'name': 'Mean', 'id': 'mean'},
                    {'name': 'Stddev', 'id': 'stddev'},
                    {'name': 'Z-score', 'id': 'z_score'},
                    {'name': 'Message', 'id': 'message'},
                ],
                page_size=15,
                sort_action='native',
                style_table={'overflowX': 'auto'},
                style_data_conditional=[
                    {'if': {'filter_query': '{severity} = "critical"'},
                     'backgroundColor': '#FEF2F2', 'color': '#991B1B'},
                    {'if': {'filter_query': '{severity} = "warning"'},
                     'backgroundColor': '#FFFBEB', 'color': '#92400E'},
                ],
                **TABLE_STYLE,
            ),
            html.Div(id='ad-feedback', className='inline-feedback mt-2'),
        ], className='surface-card'),
    ], className='page-fade')
