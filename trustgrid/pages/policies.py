try:
    from .shared import *
except ImportError:
    from shared import *

def policies_page():
    return html.Div([
        page_header('Policies (legacy)', 'Legacy policy editor. New automation should be configured from Monitoring & Automation.', eyebrow='Execution policies'),
        section_intro(
            'What this page does',
            'Define whether an active table runs daily, weekly, monthly, or on a custom schedule, and choose SQL warehouse, PySpark cluster, or workflow job execution.'
        ),
        html.Div([
            dbc.Row([
                dbc.Col([
                    dbc.Label('Table FQN'),
                    dbc.Input(id='policy-table-fqn', placeholder='catalog.schema.table'),
                ], md=4),
                dbc.Col([
                    dbc.Label('Frequency'),
                    dcc.Dropdown(id='policy-frequency', options=POLICY_FREQUENCY_OPTIONS, value='daily', clearable=False),
                ], md=2),
                dbc.Col([
                    dbc.Label('Execution mode'),
                    dcc.Dropdown(id='policy-execution-mode', options=EXECUTION_MODE_OPTIONS, value='sql_warehouse', clearable=False),
                ], md=3),
                dbc.Col([
                    dbc.Label('Trigger mode'),
                    dcc.Dropdown(id='policy-trigger-mode', options=TRIGGER_MODES, value='schedule', clearable=False),
                ], md=3),
            ], className='g-3'),
            dbc.Row([
                dbc.Col([
                    dbc.Label('Custom cron'),
                    dbc.Input(id='policy-custom-cron', placeholder='0 6 * * *'),
                ], md=3),
                dbc.Col([
                    dbc.Label('Workflow name'),
                    dbc.Input(id='policy-workflow-name', placeholder='Optional'),
                ], md=3),
                dbc.Col([
                    dbc.Label('Cluster id'),
                    dbc.Input(id='policy-cluster-id', placeholder='Optional'),
                ], md=3),
                dbc.Col([
                    dbc.Label('Slack channel'),
                    dbc.Input(id='policy-slack-channel', placeholder='#data-quality'),
                ], md=3),
            ], className='g-3 mt-1'),
            dbc.Row([
                dbc.Col(dbc.Checklist(
                    id='policy-flags',
                    options=[
                        {'label': 'Active', 'value': 'active'},
                        {'label': 'Notify on failure', 'value': 'notify'},
                    ],
                    value=['active', 'notify'],
                    inline=True,
                ), md=6),
                dbc.Col(dbc.Button('Save policy', id='policy-save-btn', color='primary'), width='auto'),
                dbc.Col(html.Div(id='policy-save-feedback', className='inline-feedback'), width=True),
            ], className='g-2 align-items-center mt-3'),
        ], className='surface-card'),
        html.Div(id='policy-table-panel', className='mt-3'),
    ], className='page-fade')