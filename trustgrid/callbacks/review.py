from trustgrid.callbacks.common import *


def register_callbacks(app):
    @app.callback(
        Output('review-kpis', 'children'),
        Output('review-table-panel', 'children'),
        Input('review-refresh-btn', 'n_clicks'),
        Input('review-status-filter', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def refresh_review_queue(_, status_filter, token, warehouse_id):
        try:
            df = suggestions_list(token or DB_TOKEN_ENV or '', approval_status=status_filter, warehouse_id=warehouse_id or '')
        except Exception as exc:
            return no_update, db_error_page('Review suggestions', exc)
        if df.empty:
            return html.Div(), empty_state('No persisted suggestions found', 'Generate an onboarding review pack first, then return here to manage the queue.')
        kpis = dbc.Row([
            dbc.Col(kpi_card('Suggestions', len(df), '📝', 'primary'), md=3),
            dbc.Col(kpi_card('Valid', int((df.get('approval_status', '') == 'valid').sum()), '✅', 'success'), md=3),
            dbc.Col(kpi_card('Invalid', int((df.get('approval_status', '') == 'invalid').sum()), '⛔', 'danger'), md=3),
            dbc.Col(kpi_card('Needs review', int((df.get('approval_status', '') == 'review').sum()), '🔎', 'warning'), md=3),
        ], className='g-3 mb-3')
        table_df = df[['suggestion_id', 'rule_name', 'column_name', 'severity', 'confidence_score', 'approval_status', 'logic_sql', 'created_at', 'session_context']].fillna('')
        tbl = dash_table.DataTable(
            id='review-table',
            data=table_df.to_dict('records'),
            columns=[{'name': c.replace('_', ' ').title(), 'id': c} for c in table_df.columns],
            row_selectable='multi',
            selected_rows=[],
            style_table={'overflowX': 'auto'},
            style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700', 'border': '1px solid #E2E8F0'},
            style_cell={'backgroundColor': '#FFFFFF', 'color': '#334155', 'border': '1px solid #F1F5F9', 'fontSize': '12px', 'padding': '10px 12px'},
            style_data_conditional=[{'if': {'row_index': 'odd'}, 'backgroundColor': '#F8FAFC'}],
            page_size=12,
        )
        return kpis, html.Div(tbl, className='surface-card fade-in')

    @app.callback(
        Output('review-action-feedback', 'children'),
        Input('review-approve-btn', 'n_clicks'),
        Input('review-reject-btn', 'n_clicks'),
        Input('review-add-rules-btn', 'n_clicks'),
        Input('review-activate-btn', 'n_clicks'),
        Input('review-delete-btn', 'n_clicks'),
        State('review-table', 'derived_virtual_data'),
        State('review-table', 'selected_rows'),
        State('session-token', 'data'),
        prevent_initial_call=True,
    )
    def update_review_status(n_approve, n_reject, n_add, n_activate, n_delete, rows, selected_rows, token):
        ctx = __import__('dash').callback_context
        if not rows or not selected_rows:
            return dbc.Alert('Select one or more suggestions first.', color='warning')
        suggestion_ids = [rows[i]['suggestion_id'] for i in selected_rows if i < len(rows)]
        trig = ctx.triggered[0]['prop_id']
        if 'review-add-rules-btn' in trig:
            rules_created, mappings_created, msg = promote_suggestions(suggestion_ids, token or DB_TOKEN_ENV or '', mode='rules_only')
            return dbc.Alert(f'Added {rules_created} rule(s) to the Rules catalog.' if rules_created else msg, color='success' if rules_created else 'danger')
        if 'review-activate-btn' in trig:
            rules_created, mappings_created, msg = promote_suggestions(suggestion_ids, token or DB_TOKEN_ENV or '', mode='activate')
            return dbc.Alert(f'Activated {rules_created} rule(s) and created {mappings_created} mapping(s).' if rules_created else msg, color='success' if rules_created else 'danger')
        if 'review-delete-btn' in trig:
            count, msg = suggestions_delete(suggestion_ids, token or DB_TOKEN_ENV or '')
            return dbc.Alert(f'Deleted {count} suggestion(s).' if count else msg, color='success' if count else 'danger')
        status = 'approved' if 'review-approve-btn' in trig else 'rejected'
        count, msg = suggestions_update_status(suggestion_ids, status, token or DB_TOKEN_ENV or '')
        return dbc.Alert(f'Updated {count} suggestion(s) to {status}.' if count else msg, color='success' if count else 'danger')
