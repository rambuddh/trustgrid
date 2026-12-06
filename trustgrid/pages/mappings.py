try:
    from .shared import *
except ImportError:
    from shared import *


def mappings_page():
    return html.Div([
        page_header('Mappings', 'See which rules are mapped to which table columns and control mapping-level activation.', eyebrow='Application layer'),
        section_intro('What this page does', 'Shows rule-to-column assignments. Effective status depends on both the base rule and mapping state.'),
        html.Div([
            dbc.Row([
                dbc.Col(dbc.Input(id='mappings-rule-filter', placeholder='Filter by rule name'), md=3),
                dbc.Col(dbc.Input(id='mappings-table-filter', placeholder='Filter by table name or FQN'), md=3),
                dbc.Col(dbc.Input(id='mappings-column-filter', placeholder='Filter by column name'), md=3),
                dbc.Col(dcc.Dropdown(id='mappings-status-filter', options=[{'label': 'Active', 'value': 'active'}, {'label': 'Inactive', 'value': 'inactive'}], placeholder='Effective status'), md=3),
            ], className='g-3'),
            dbc.Row([
                dbc.Col(dbc.Button('Refresh', id='mappings-refresh-btn', color='secondary', className='me-2'), width='auto'),
                dbc.Col(dbc.Button('Activate selected mappings', id='mappings-activate-btn', color='success', className='me-2'), width='auto'),
                dbc.Col(dbc.Button('Deactivate selected mappings', id='mappings-deactivate-btn', color='warning'), width='auto'),
                dbc.Col(html.Div(id='mappings-action-feedback', className='inline-feedback'), width=True),
            ], className='g-2 align-items-center mt-3'),
        ], className='surface-card'),
        html.Div(id='mappings-kpis'),
        html.Div(id='mappings-table-panel'),
    ], className='page-fade')



