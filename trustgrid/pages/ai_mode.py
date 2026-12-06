try:
    from .shared import *
except ImportError:
    from shared import *


def ai_mode_page():
    return html.Div([
        dcc.Store(id='ai-chat-history', storage_type='session', data=[]),
        page_header('AI Mode', 'Chat with TrustGrid about failing tables, failing rules, improved coverage, and likely upstream causes for selected dates.', eyebrow='AI copilot'),
        dbc.Row([
            dbc.Col(html.Div([
                section_intro('Ask QA questions', 'Use natural language to ask what failed, what improved, which tables are noisy, or where lineage may be involved.', tip='Example: Why did customer_dim start failing last week, and which upstream tables should I inspect?'),
                dbc.Label('Question'),
                dbc.Textarea(id='ai-chat-question', placeholder='Ask about failing tables, improved rules, duplicate spikes, null spikes, or likely root causes...', style={'minHeight': '140px'}, className='mb-3'),
                dbc.Row([
                    dbc.Col([dbc.Label('Date from'), dbc.Input(id='ai-chat-date-from', type='date')], md=4),
                    dbc.Col([dbc.Label('Date to'), dbc.Input(id='ai-chat-date-to', type='date')], md=4),
                    dbc.Col([dbc.Label('Focus table'), dcc.Dropdown(id='ai-chat-table', options=[], placeholder='Optional table focus')], md=4),
                ], className='g-3 mb-3'),
                dbc.Row([
                    dbc.Col([dbc.Label('Focus rule'), dcc.Dropdown(id='ai-chat-rule', options=[], placeholder='Optional rule focus')], md=8),
                    dbc.Col([dbc.Label(' '), dbc.Button('Ask AI', id='ai-chat-submit', color='primary', className='w-100')], md=4),
                ], className='g-3 mb-2'),
                html.Div(id='ai-chat-inline-msg', className='mt-2'),
            ], className='surface-card h-100'), md=5),
            dbc.Col(html.Div([
                section_intro('Conversation', 'AI responses are grounded on run history, rule metrics, result trends, and lineage when a focus table is supplied.'),
                html.Div(id='ai-chat-response-panel')
            ], className='surface-card h-100'), md=7),
        ], className='g-4'),
    ], className='page-fade')
