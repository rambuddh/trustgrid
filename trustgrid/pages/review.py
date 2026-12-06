try:
    from .shared import *
except ImportError:
    from shared import *


def review_suggestions_page():
    return html.Div([
        page_header('Review Suggestions', 'Review AI and reusable-rule suggestions, see validity status, and approve or reject them before activation.', eyebrow='Validation queue'),
        section_intro('What this page does', 'Shows valid, invalid, and review-needed suggestions persisted from onboarding runs.'),
        html.Div([
            dbc.Row([
                dbc.Col(dcc.Dropdown(id='review-status-filter', options=SUGGESTION_STATUS_OPTIONS, placeholder='Filter by suggestion status'), md=3),
                dbc.Col(dbc.Button('Refresh', id='review-refresh-btn', color='secondary'), md=2),
                dbc.Col(dbc.Button('Approve selected', id='review-approve-btn', color='success', className='me-2'), width='auto'),
                dbc.Col(dbc.Button('Reject selected', id='review-reject-btn', color='warning', className='me-2'), width='auto'),
                dbc.Col(dbc.Button('Add selected to Rules', id='review-add-rules-btn', color='primary', className='me-2'), width='auto'),
                dbc.Col(dbc.Button('Activate selected', id='review-activate-btn', color='info', className='me-2'), width='auto'),
                dbc.Col(dbc.Button('Delete selected', id='review-delete-btn', color='danger'), width='auto'),
                dbc.Col(html.Div(id='review-action-feedback', className='inline-feedback'), width=True),
            ], className='g-2 align-items-center'),
        ], className='surface-card'),
        html.Div(id='review-kpis'),
        html.Div(id='review-table-panel'),
    ], className='page-fade')
