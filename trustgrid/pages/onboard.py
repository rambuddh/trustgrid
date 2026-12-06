try:
    from .shared import *
except ImportError:
    from shared import *


def onboard_page():
    return html.Div([
        page_header(
            'Design Coverage',
            'Profile a table, give AI the right amount of context, inspect selected columns, and generate a rules pack with an optional pro workflow for complex design.',
            eyebrow='Coverage design studio'
        ),

        html.Div([
            html.Div([
                html.Div('Choose the source table', className='card-title-sm'),
                html.Div(
                    'Load Unity Catalog assets, inspect the selected table schema/profile, and review columns before generating rules.',
                    className='card-copy'
                ),
                dbc.Row([
                    dbc.Col([
                        dbc.Label('Catalog'),
                        dcc.Dropdown(id='onboard-catalog', placeholder='Select catalog')
                    ], md=4),
                    dbc.Col([
                        dbc.Label('Schema'),
                        dcc.Dropdown(id='onboard-schema', placeholder='Select schema')
                    ], md=4),
                    dbc.Col([
                        dbc.Label('Table'),
                        dcc.Dropdown(id='onboard-table', placeholder='Select table')
                    ], md=4),
                ], className='g-3 mb-3'),
                dbc.Row([
                    dbc.Col(dbc.Button('Load catalogs', id='onboard-load-btn', color='secondary', className='me-2'), width='auto'),
                    dbc.Col(dbc.Button('Inspect table', id='onboard-inspect-btn', color='primary'), width='auto'),
                    dbc.Col(html.Div(id='onboard-load-feedback', className='inline-feedback'), width=True),
                ], className='g-2 align-items-center'),
            ], className='surface-card coverage-source-card'),

            html.Div(id='onboard-profile-panel', className='mt-3'),
            html.Div(id='onboard-existing-rules-panel', className='mt-3'),
        ], className='coverage-stack'),

        html.Div([
            html.Div([
                html.Div('Generate the rules pack', className='card-title-sm'),
                html.Div(
                    'Use the simple prompt for normal rule generation. Turn on Pro Mode only when you want AI to consider advanced logic and complex relationships.',
                    className='card-copy'
                ),
                # html.Div([
                #     dbc.Switch(
                #         id='onboard-pro-mode',
                #         label='Pro Mode — give advanced rule-design context',
                #         value=False,
                #         className='mt-2'
                #     ),
                # ], className='coverage-rule-banner mb-3'),
                html.Div([
                    dbc.Label('What should AI know about this table?'),
                    dbc.Textarea(
                        id='onboard-context',
                        rows=5,
                        placeholder='Describe the table purpose, uniqueness expectations, refresh pattern, key relationships, or any critical business rules AI should respect.'
                    ),
                ], className='coverage-accent surface-card tight'),
                dbc.Row([
                    dbc.Col([
                        dbc.Label('Activation mode'),
                        dcc.Dropdown(id='onboard-activation-mode', options=ACTIVATION_MODES, value='selective', clearable=False),
                    ], md=4),
                    dbc.Col([
                        dbc.Label('Monitoring trigger mode'),
                        dcc.Dropdown(id='onboard-trigger-mode', options=TRIGGER_MODES, value='delta_version', clearable=False),
                    ], md=4),
                    dbc.Col([
                        dbc.Label('Need inspiration?'),
                        html.Div(
                            'If the table has strong keys, hierarchies, or business dependencies, Pro Mode helps AI design deeper rules.',
                            className='card-copy'
                        ),
                    ], md=4),
                ], className='g-3 mt-1'),
                dbc.Row([
                    dbc.Col(dbc.Button('AI Review Description', id='onboard-ai-review-btn', color='secondary', className='me-2'), width='auto'),
                    dbc.Col(dbc.Button('View Sample', id='onboard-sample-rules-btn', color='light', className='me-2'), width='auto'),
                    dbc.Col(dbc.Button('Test Selected Rules', id='onboard-test-btn', color='info', className='me-2'), width='auto'),
                    dbc.Col(dbc.Button('Generate AI rules pack', id='onboard-generate-btn', color='primary', className='me-2'), width='auto'),
                    dbc.Col(dbc.Button('Save suggestions', id='onboard-save-btn', color='warning', className='me-2'), width='auto'),
                    dbc.Col(dbc.Button('Activate selected rules', id='onboard-activate-btn', color='success'), width='auto'),
                    dbc.Col(html.Div(id='onboard-generate-feedback', className='inline-feedback'), width=True),
                ], className='g-2 align-items-center mt-3'),

                html.Div(id='onboard-save-feedback', className='inline-feedback mt-2'),

                dcc.Store(id='onboard-profile-store'),
                dcc.Store(id='onboard-suggestions-store'),
                dcc.Store(id='onboard-reviewed-description-store'),
                dcc.Store(id='onboard-generated-complex-rules-store'),
                dcc.Store(id='onboard-rule-history-store'),

                html.Div(id='onboard-review-panel', className='mt-3'),
                html.Div(id='onboard-test-panel', className='mt-3'),
                html.Div(id='onboard-suggestions-panel', className='mt-3'),
            ], className='surface-card coverage-rule-card'),
        ], className='coverage-stack mt-3'),

        dbc.Offcanvas([
            html.Div('Pro Mode — advanced context for complex rules', className='card-title-sm'),
            html.Div(
                'Use these only when AI needs deeper logic such as hierarchy consistency, cross-column dependencies, generated fields, or table-level business rules.',
                className='card-copy mb-3'
            ),
            html.Div([
                dbc.Label('Column generation logic'),
                dbc.Textarea(
                    id='onboard-generation-logic',
                    rows=4,
                    placeholder='Explain how important columns are generated, refreshed, inserted-overwritten, or derived.'
                ),
            ], className='mb-3'),
            html.Div([
                dbc.Label('Column relations and hierarchy rules'),
                dbc.Textarea(
                    id='onboard-column-relations',
                    rows=4,
                    placeholder='Describe cross-column dependencies, one-to-one mappings, parent-child hierarchy rules, or referential expectations.'
                ),
            ], className='mb-3'),
            html.Div([
                dbc.Label('Good / bad examples'),
                dbc.Textarea(
                    id='onboard-examples',
                    rows=4,
                    placeholder='Provide example records or scenarios to help AI understand correct and incorrect outcomes.'
                ),
            ], className='mb-3'),
            html.Div(className='coverage-detail-grid', children=[
                html.Div([
                    dbc.Label('Target columns for complex rules'),
                    dcc.Dropdown(id='onboard-complex-columns', multi=True, placeholder='Optional target columns'),
                ]),
                html.Div([
                    dbc.Label('Severity'),
                    dcc.Dropdown(
                        id='onboard-complex-severity',
                        options=[{'label': x.title(), 'value': x} for x in ['critical', 'warning', 'info']],
                        value='warning',
                        clearable=False,
                    ),
                ]),
                html.Div([
                    dbc.Label('Save destination'),
                    dcc.Dropdown(
                        id='onboard-complex-save-mode',
                        options=[
                            {'label': 'Save to Review Suggestions', 'value': 'review'},
                            {'label': 'Save to Rules as draft', 'value': 'rules_draft'},
                        ],
                        value='review',
                        clearable=False,
                    ),
                ]),
                html.Div([
                    dbc.Label('Advanced action'),
                    html.Div(
                        'Generate deeper rules only when you need cross-column or hierarchy-aware logic.',
                        className='card-copy'
                    ),
                ]),
            ]),
            dbc.Row([
                dbc.Col(dbc.Button('Generate complex rule draft', id='onboard-complex-generate-btn', color='primary'), width='auto'),
                dbc.Col(html.Div(id='onboard-complex-feedback', className='inline-feedback'), width=True),
            ], className='g-2 align-items-center mt-3'),
            html.Div(id='onboard-complex-preview-panel', className='mt-3'),
        ], id='onboard-pro-mode-panel', is_open=False, placement='end', title='Pro Mode'),

        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle('AI Review Description')),
            dbc.ModalBody([
                html.Div(id='onboard-app-modal-shell-body'),
                dbc.Button('Use reviewed context', id='onboard-use-reviewed-btn', color='primary', className='mt-3 me-2'),
            ]),
            dbc.ModalFooter(dbc.Button('Close', id='onboard-ai-review-close-btn', color='secondary')),
        ], id='onboard-app-modal-shell', is_open=False, size='xl', centered=False, class_name='app-modal-shell', backdrop=False, scrollable=True),

        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle('Sample rules')),
            dbc.ModalBody(html.Div(id='onboard-sample-rules-modal-body')),
            dbc.ModalFooter(dbc.Button('Close', id='onboard-sample-rules-close-btn', color='secondary')),
        ], id='onboard-sample-rules-modal', is_open=False, size='lg'),

        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle('Complex rule review')),
            dbc.ModalBody(html.Div(id='onboard-complex-review-modal-body')),
            dbc.ModalFooter([
                dbc.Button('Save selected', id='onboard-complex-save-btn', color='primary', className='me-2'),
                dbc.Button('Close', id='onboard-complex-close-btn', color='secondary'),
            ]),
        ], id='onboard-complex-review-modal', is_open=False, size='xl', centered=False, class_name='app-modal-shell', backdrop=False, scrollable=True),
    ], className='page-fade')