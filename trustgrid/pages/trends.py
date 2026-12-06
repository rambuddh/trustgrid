try:
    from .shared import *
except ImportError:
    from shared import *


def trends_page():
    return html.Div([
        page_header('Trends', 'Track rule health, failure patterns, and execution coverage with a cleaner visual story.', eyebrow='Operational analytics'),
        section_intro('What this page does', 'Use this view to understand quality trends across runs, tables, and reusable rules.'),
        html.Div([
            dbc.Row([
                dbc.Col([
                    dbc.Label('Date range'),
                    dcc.DatePickerRange(id='trends-date-range', display_format='YYYY-MM-DD'),
                ], md=4),
                dbc.Col([
                    dbc.Label('Table filter'),
                    dcc.Dropdown(id='trends-table-filter', multi=True, placeholder='Filter by table'),
                ], md=4),
                dbc.Col([
                    dbc.Label('Rule filter'),
                    dcc.Dropdown(id='trends-rule-filter', multi=True, placeholder='Filter by rule'),
                ], md=4),
            ], className='g-3'),
            dbc.Row([
                dbc.Col(dbc.Button('Refresh', id='trends-refresh-btn', color='secondary', className='me-2'), width='auto'),
                dbc.Col(html.Div(id='trends-feedback', className='inline-feedback'), width=True),
            ], className='g-2 align-items-center mt-3'),
        ], className='surface-card'),
        html.Div(id='trends-kpis', className='mt-3'),
        html.Div(id='trends-chart-panel', className='mt-3'),
        html.Div(id='trends-table-panel', className='mt-3'),
    ], className='page-fade')
