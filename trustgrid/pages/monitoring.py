try:
    from .shared import *
except ImportError:
    from shared import *


def monitoring_page():
    return html.Div([
        page_header(
            'Monitoring & Automation',
            'Manage monitored tables, triggers, schedules, compute mode, thresholds, and downstream alerting.',
            eyebrow='Operational command center',
        ),

        # ── Action bar ──
        html.Div([
            dbc.Row([
                dbc.Col(dbc.Button('Refresh all', id='monitoring-refresh-btn', color='secondary', size='sm', className='me-2'), width='auto'),
                dbc.Col(dbc.Button('Analyze freshness', id='monitoring-freshness-btn', color='primary', size='sm', className='me-2'), width='auto'),
                dbc.Col(dbc.Button('Detect anomalies', id='monitoring-anomaly-btn', color='warning', size='sm', className='me-2'), width='auto'),
                dbc.Col(dbc.Button('Remove selected', id='monitoring-remove-btn', color='danger', size='sm'), width='auto'),
                dbc.Col(html.Div(id='monitoring-action-feedback', className='inline-feedback'), width=True),
            ], className='g-2 align-items-center'),
        ], className='surface-card'),

        # ── KPIs ──
        html.Div(id='monitoring-overview-panel', className='mt-3'),

        # ── Anomaly alerts ──
        html.Div(id='monitoring-anomaly-panel', className='mt-3'),

        # ── Freshness SLA panel ──
        html.Div(id='monitoring-freshness-panel', className='mt-3'),

        # ── Monitored tables ──
        html.Div(id='monitoring-table-panel', className='mt-3'),

        # ── Delta Trigger Live Status ──────────────────────────────────────
        html.Div(className='surface-card mt-3', children=[
            html.Div(className='d-flex justify-content-between align-items-center mb-3', children=[
                html.Div(children=[
                    html.Div('Delta Trigger Status', className='card-title-sm'),
                    html.Div(
                        'Tables with trigger mode set to "Delta version" are watched '
                        'automatically. Runs fire when a new Delta version is detected.',
                        className='card-copy',
                    ),
                ]),
                dbc.Button('Check now', id='monitoring-delta-check-btn',
                           color='primary', size='sm', className='btn btn-primary'),
            ]),
            dcc.Interval(id='monitoring-delta-interval', interval=30_000,
                         n_intervals=0, disabled=False),
            html.Div(id='monitoring-delta-status-panel'),
        ]),

        # ── Recent Failed Records panel ───────────────────────────────────
        html.Div(className='surface-card mt-3', children=[
            html.Div(className='d-flex justify-content-between align-items-center mb-2', children=[
                html.Div('Recent Failed Records', className='card-title-sm'),
                dbc.Button('View all', id='monitoring-view-all-failures-btn',
                           href='/failed-records', external_link=False,
                           color='light', size='sm', className='btn btn-secondary'),
            ]),
            html.Div(
                'Shows recent failed rows captured during rule execution.',
                className='card-copy mb-2'
            ),
            html.Div(id='monitoring-failed-records-panel'),
        ]),

        # ── Trigger mode modal ──
        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle('Update trigger mode')),
            dbc.ModalBody([
                dbc.Label('Table'),
                dbc.Input(id='monitoring-edit-table-fqn', disabled=True, className='mb-3'),

                dbc.Label('Trigger mode'),
                dcc.Dropdown(
                    id='monitoring-edit-trigger-mode',
                    options=[
                        {'label': 'Delta version — run when table updates', 'value': 'delta_version'},
                        {'label': 'Change Data Feed — run on CDF changes', 'value': 'cdf'},
                        {'label': 'Scheduled — run on a cron schedule', 'value': 'schedule'},
                        {'label': 'Manual — run only when triggered by user', 'value': 'manual'},
                    ],
                    clearable=False,
                    className='mb-3',
                ),

                html.Div(
                    'Delta version mode will automatically run QA checks whenever the table receives new writes.',
                    className='card-copy'
                ),
            ]),
            dbc.ModalFooter([
                dbc.Button('Save', id='monitoring-edit-save-btn', color='primary', className='me-2'),
                dbc.Button('Cancel', id='monitoring-edit-cancel-btn', color='secondary'),
            ]),
        ], id='monitoring-edit-modal', is_open=False, size='md', centered=False, class_name='app-modal-shell', content_class_name='rule-studio-content', backdrop=False, scrollable=True),
    ], className='page-fade')