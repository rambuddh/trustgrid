try:
    from .shared import *
except ImportError:
    from shared import *


def autonomous_ops_page():
    return html.Div([
        dcc.Store(id='autonomy-last-run-store', storage_type='session', data={}),
        page_header(
            'Autonomous Ops',
            'Operate the framework as an AI data engineer: learn from runs, open incidents, flag anomalies, and coordinate Jira/Slack actions from one control tower.',
            eyebrow='AI control tower',
            actions=[
                dbc.Button('Run autonomy scan', id='autonomy-run-btn', color='primary', className='me-2'),
                dbc.Button('Refresh', id='autonomy-refresh-btn', color='light'),
            ],
        ),
        dbc.Row([
            dbc.Col(kpi_card('Open incidents', '—', '🚨', 'danger'), md=3, id='autonomy-kpi-open-wrap'),
            dbc.Col(kpi_card('Critical', '—', '🔥', 'warning'), md=3, id='autonomy-kpi-critical-wrap'),
            dbc.Col(kpi_card('Learning recs', '—', '🧠', 'primary'), md=3, id='autonomy-kpi-learning-wrap'),
            dbc.Col(kpi_card('Stale tables', '—', '⏰', 'secondary'), md=3, id='autonomy-kpi-stale-wrap'),
        ], className='g-3 autonomy-kpi-row mb-3'),
        dbc.Row([
            dbc.Col(html.Div([
                section_intro('Autonomy controls', 'Decide whether the AI engine should only recommend actions or also create Jira and Slack notifications when strong evidence exists.'),
                dbc.Row([
                    dbc.Col([
                        dbc.Label('Table focus (optional)'),
                        dcc.Dropdown(id='autonomy-table-focus', options=[], placeholder='Focus the summary on one table')
                    ], md=6),
                    dbc.Col([
                        dbc.Label('Mode'),
                        dcc.Dropdown(
                            id='autonomy-mode',
                            options=[
                                {'label': 'Recommendation only', 'value': 'recommend'},
                                {'label': 'Recommend + Jira', 'value': 'jira'},
                                {'label': 'Recommend + Jira + Slack', 'value': 'jira_slack'},
                            ],
                            value='recommend',
                            clearable=False,
                        )
                    ], md=6),
                ], className='g-3'),
                html.Div(id='autonomy-inline-feedback', className='mt-3'),
                html.Div(id='autonomy-summary-panel', className='autonomy-feed mt-3'),
            ], className='surface-card h-100'), md=5),
            dbc.Col(html.Div([
                section_intro('What the AI engine is learning', 'Recent rule behavior is converted into drift, noise, and threshold recommendations so the system can improve instead of only alerting.'),
                html.Div(id='autonomy-learning-table-wrap', className='table-wrap'),
            ], className='surface-card h-100'), md=7),
        ], className='g-4'),
        dbc.Row([
            dbc.Col(html.Div([
                section_intro('Incident queue', 'Grouped data quality incidents with current ownership, last-seen time, and integration status.'),
                html.Div(id='autonomy-incidents-table-wrap', className='table-wrap'),
            ], className='surface-card h-100'), md=7),
            dbc.Col(html.Div([
                section_intro('Anomaly + freshness watch', 'A compact feed of spikes, trend breaks, and stale-table risk that can trigger autonomous follow-up.'),
                html.Div(id='autonomy-watch-feed', className='autonomy-feed'),
            ], className='surface-card h-100'), md=5),
        ], className='g-4 mt-1'),
    ], className='page-fade')
