from trustgrid.callbacks.common import *


def register_callbacks(app):
    @app.callback(
        Output('mappings-kpis', 'children'),
        Output('mappings-table-panel', 'children'),
        Input('url', 'pathname'),
        Input('mappings-refresh-btn', 'n_clicks'),
        Input('catalog-tabs', 'active_tab'),
        Input('catalog-content-ready', 'data'),
        Input('mappings-rule-filter', 'value'),
        Input('mappings-table-filter', 'value'),
        Input('mappings-column-filter', 'value'),
        Input('mappings-status-filter', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def refresh_mappings(pathname, _refresh, catalog_tab, catalog_ready, rule_filter, table_filter, col_filter, status_filter, token, warehouse_id):
        if pathname == '/mappings':
            pass  # direct route
        elif catalog_ready == 'tab-mappings':
            pass  # catalog just rendered the mappings tab — guaranteed DOM-ready
        elif pathname == '/catalog' and catalog_tab == 'tab-mappings':
            pass  # re-filter while already on mappings tab
        else:
            return no_update, no_update
        try:
            df = map_list(token or DB_TOKEN_ENV or '', rule_filter=rule_filter, table_filter=table_filter, col_filter=col_filter, status_filter=status_filter, warehouse_id=warehouse_id or '')
        except Exception as exc:
            return no_update, db_error_page('Mappings', exc)
        if df.empty:
            return html.Div(), empty_state('No mappings found', 'There are no rule-column mappings matching the current filters.')
        kpis = dbc.Row([
            dbc.Col(kpi_card('Mappings', len(df), '🧩', 'primary'), md=3),
            dbc.Col(kpi_card('Effective active', int((df.get('effective_status', '') == 'active').sum()), '✅', 'success'), md=3),
            dbc.Col(kpi_card('Inactive', int((df.get('effective_status', '') == 'inactive').sum()), '⏸️', 'warning'), md=3),
            dbc.Col(kpi_card('Distinct tables', len(df.get('table_fqn', pd.Series(dtype=str)).astype(str).unique()), '🗂️', 'secondary'), md=3),
        ], className='g-3 mb-3')
        table_df = df[['mapping_id', 'table_fqn', 'column_name', 'rule_name', 'category', 'mapping_status', 'rule_active', 'effective_status', 'effective_severity', 'notes']].fillna('')
        tbl = dash_table.DataTable(
            id='mappings-table',
            data=table_df.to_dict('records'),
            columns=[{'name': c.replace('_', ' ').title(), 'id': c} for c in table_df.columns],
            row_selectable='multi',
            selected_rows=[],
            style_table={'overflowX': 'auto'},
            style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700', 'border': '1px solid #E2E8F0'},
            style_cell={'backgroundColor': '#FFFFFF', 'color': '#334155', 'border': '1px solid #F1F5F9', 'fontSize': '12px', 'padding': '10px 12px', 'whiteSpace': 'normal', 'height': 'auto'},
            style_data_conditional=[{'if': {'row_index': 'odd'}, 'backgroundColor': '#F8FAFC'}],
            page_size=12,
        )
        return kpis, html.Div(tbl, className='surface-card fade-in')

    @app.callback(
        Output('mappings-action-feedback', 'children'),
        Input('mappings-activate-btn', 'n_clicks'),
        Input('mappings-deactivate-btn', 'n_clicks'),
        State('mappings-table', 'derived_virtual_data'),
        State('mappings-table', 'selected_rows'),
        State('session-token', 'data'),
        prevent_initial_call=True,
    )
    def update_mapping_status(n_activate, n_deactivate, rows, selected_rows, token):
        ctx = __import__('dash').callback_context
        if not rows or not selected_rows:
            return dbc.Alert('Select one or more mappings first.', color='warning')
        selected_mapping_ids = [rows[i]['mapping_id'] for i in selected_rows if i < len(rows)]
        target_status = 'active' if 'mappings-activate-btn' in ctx.triggered[0]['prop_id'] else 'inactive'
        count, msg = map_set_status(selected_mapping_ids, target_status, token or DB_TOKEN_ENV or '')
        return dbc.Alert(f'Updated {count} mapping(s) to {target_status}.' if count else msg, color='success' if count else 'danger')

