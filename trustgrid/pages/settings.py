try:
    from .shared import *
except ImportError:
    from shared import *

from trustgrid.tg_components import credential_help_modal, readiness_center_card, runtime_scope_variables_card, admin_ai_access_modal


def settings_page():
    return html.Div([
        page_header('Settings', 'Manage runtime configuration, SQL warehouse selection, and environment readiness.', eyebrow='System settings', actions=[
            dbc.Button('🛠 Env config', id='open-admin-readiness-modal', color='light',
                       size='sm', className='me-2 btn btn-secondary'),
            dbc.Tooltip('Shows which environment variables are set at startup', target='open-admin-readiness-modal'),
            dbc.Button('✨ Live status', id='open-admin-feature-modal', color='primary',
                       size='sm', className='btn btn-primary'),
            dbc.Tooltip('Shows live session readiness based on current token & warehouse', target='open-admin-feature-modal'),
        ]),
        section_intro('What this page does', 'Use this page for session token setup, SQL warehouse selection, connectivity tests, and environment readiness checks.'),
        html.Div(id="settings-readiness-center"),
        runtime_scope_variables_card(),
        admin_runtime_config_card(),
        admin_ai_access_modal(),
        credential_help_modal(),
        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle('Deployment readiness')),
            dbc.ModalBody(html.Div(id='admin-readiness-modal-body')),
        ], id='admin-readiness-modal', is_open=False, size='lg', centered=False, class_name='app-modal-shell', backdrop=False, scrollable=True),
        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle('Live session status')),
            dbc.ModalBody(html.Div(id='admin-feature-modal-body')),
        ], id='admin-feature-modal', is_open=False, size='lg', centered=False, class_name='app-modal-shell', backdrop=False, scrollable=True),
    ], className='page-fade')


def advanced_placeholder(title: str, description: str):
    return html.Div([
        page_header(title, description, eyebrow='Advanced workflow'),
        html.Div([
            html.Div('This area remains available for specialist use, but most teams should start from Base Rules, Mappings, Review Suggestions, and Run Rules.', className='card-copy'),
            dcc.Link('Return to quality control plane', href='/base-rules', className='primary-link-button')
        ], className='surface-card')
    ], className='page-fade')


def suggestions_review_table(rows):
    if not rows:
        return empty_state('No suggestions yet', 'Run AI suggestion generation after profiling a table to review proposed rules and mappings.')
    data = []
    for row in rows:
        data.append({
            'suggestion_id': row.get('suggestion_id', ''),
            'Rule': row.get('rule_name', row.get('name', '')),
            'Column': row.get('column_name', ''),
            'Severity': row.get('severity', 'warning'),
            'Confidence': round(float(row.get('confidence', row.get('confidence_score', 0))) * 100, 0),
            'Validity': row.get('validity_status', row.get('approval_status', 'review')),
            'Decision': row.get('decision', 'review'),
            'Validation': row.get('validation_message', row.get('reason', row.get('rationale', ''))),
            'Tags': ', '.join(row.get('tags', [])) if isinstance(row.get('tags'), list) else str(row.get('tags', '')),
            'Source': row.get('source', ''),
        })
    return dash_table.DataTable(
        id='onboard-review-table',
        data=data,
        columns=[
            {'name': 'suggestion_id', 'id': 'suggestion_id', 'hideable': True},
            {'name': 'Rule', 'id': 'Rule'},
            {'name': 'Column', 'id': 'Column'},
            {'name': 'Severity', 'id': 'Severity'},
            {'name': 'Confidence', 'id': 'Confidence'},
            {'name': 'Validity', 'id': 'Validity'},
            {'name': 'Decision', 'id': 'Decision'},
            {'name': 'Validation', 'id': 'Validation'},
            {'name': 'Tags', 'id': 'Tags'},
            {'name': 'Source', 'id': 'Source'},
        ],
        editable=True,
        row_selectable='multi',
        selected_rows=[],
        page_size=10,
        style_table={'overflowX': 'auto'},
        **TABLE_STYLE,
    )


