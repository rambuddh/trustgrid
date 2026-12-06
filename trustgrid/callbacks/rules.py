from trustgrid.callbacks.common import *
from trustgrid.tg_rules import br_update_definition, logic_sql_for_rule_row, display_sql_for_rule_row
from trustgrid.tg_validation import validate_sql_logic


def register_callbacks(app):

    # ── Tab switching ─────────────────────────────────────────────────────────
    @app.callback(
        Output('rules-tab-content', 'children'),
        Input('rules-tabs', 'active_tab'),
    )
    def switch_rules_tab(tab):
        from trustgrid.pages.rules import base_rules_catalog_tab, cross_table_rules_tab
        if tab == 'tab-cross':
            return cross_table_rules_tab()
        return base_rules_catalog_tab()

    # ── Hierarchy collapse toggle moved to trustgrid.callbacks.cross_table_rules
    # (kept here previously caused a Dash duplicate-Output crash that left
    # every page blank when the routing callback never registered).

    @app.callback(
        Output('base-rules-category', 'options'),
        Input('base-rules-refresh-btn', 'n_clicks'),
    )
    def load_base_rule_categories(_):
        return [{'label': c.replace('_', ' ').title(), 'value': c} for c in RULE_CATEGORIES]

    @app.callback(
        Output('base-rules-kpis', 'children'),
        Output('base-rules-table-panel', 'children'),
        Input('url', 'pathname'),
        Input('base-rules-refresh-btn', 'n_clicks'),
        Input('catalog-tabs', 'active_tab'),
        Input('catalog-content-ready', 'data'),
        Input('base-rules-search', 'value'),
        Input('base-rules-category', 'value'),
        Input('base-rules-severity', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def refresh_base_rules(pathname, _refresh, catalog_tab, catalog_ready, search, category, severity, token, warehouse_id):
        if pathname in ('/rules', '/cross-table-rules'):
            pass  # direct route
        elif catalog_ready == 'tab-rules':
            pass  # catalog just rendered the rules tab — guaranteed DOM-ready
        elif pathname == '/catalog' and catalog_tab == 'tab-rules':
            pass  # re-filter while already on rules tab
        else:
            return no_update, no_update
        wid = warehouse_id or ''
        try:
            df = br_list_with_stats(token or DB_TOKEN_ENV or '', search=search, category=category, severity=severity, warehouse_id=wid)
        except Exception as exc:
            return no_update, db_error_page('Base rules', exc)
        if df.empty:
            return html.Div(), empty_state('No rules found', 'There are no rules matching the current filters.')
        distinct_tables = 0
        try:
            maps_df = map_list(token or DB_TOKEN_ENV or '', warehouse_id=wid)
            if not maps_df.empty and 'table_fqn' in maps_df.columns:
                distinct_tables = int(maps_df['table_fqn'].astype(str).nunique())
        except Exception:
            distinct_tables = 0

        kpis = dbc.Row([
            dbc.Col(kpi_card('Rules', len(df), '📚', 'primary'), md=3),
            dbc.Col(kpi_card('Active rules', int(df.get('is_active', False).fillna(False).astype(bool).sum()), '✅', 'success'), md=3),
            dbc.Col(kpi_card('Total mappings', int(df.get('total_mappings', 0).fillna(0).sum()), '🧩', 'secondary'), md=3),
            dbc.Col(kpi_card('Distinct tables', distinct_tables, '🗂️', 'purple'), md=3),
        ], className='g-3 mb-3')

        table_df = df[['rule_id', 'rule_name', 'category', 'severity', 'is_active', 'total_mappings', 'active_mappings', 'mapped_tables', 'rule_source', 'rule_description', 'rule_expression', 'parameters']].fillna('')
        table_df = table_df.copy()
        maps_df = map_list(token or DB_TOKEN_ENV or '', warehouse_id=wid)
        if not maps_df.empty:
            first_map = maps_df.sort_values('assigned_at', ascending=False).drop_duplicates(subset=['rule_id'])[['rule_id', 'table_fqn', 'catalog_name', 'schema_name', 'table_name', 'column_name']]
            table_df = table_df.merge(first_map, on='rule_id', how='left')
        table_df['logic_sql'] = table_df.apply(lambda r: display_sql_for_rule_row(r.to_dict(), r.to_dict(), token or DB_TOKEN_ENV or '', warehouse_id or ''), axis=1)
        table_df['run'] = '▶️'
        display_cols = [c for c in table_df.columns if c not in ('rule_expression', 'parameters')]
        tbl = dash_table.DataTable(
            id='base-rules-table',
            data=table_df.to_dict('records'),
            columns=[{'name': '▶️' if c == 'run' else c.replace('_', ' ').title(), 'id': c} for c in display_cols],
            row_selectable='multi',
            selected_rows=[],
            active_cell=None,
            style_table={'overflowX': 'auto'},
            style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700', 'border': '1px solid #E2E8F0'},
            style_cell={'backgroundColor': '#FFFFFF', 'color': '#334155', 'border': '1px solid #F1F5F9', 'fontSize': '12px', 'padding': '10px 12px', 'whiteSpace': 'normal', 'height': 'auto'},
            style_cell_conditional=[{'if': {'column_id': 'run'}, 'width': '40px', 'textAlign': 'center', 'cursor': 'pointer', 'fontSize': '16px'}],
            style_data_conditional=[{'if': {'row_index': 'odd'}, 'backgroundColor': '#F8FAFC'}],
            page_size=12,
        )
        return kpis, html.Div(tbl, className='surface-card fade-in')

    @app.callback(
        Output('base-rule-editor-modal', 'is_open', allow_duplicate=True),
        Output('base-rule-editor-meta', 'children'),
        Output('base-rule-editor-description', 'value'),
        Output('base-rule-editor-expression', 'value'),
        Output('base-rule-editor-state', 'data'),
        Output('base-rule-editor-valid-state', 'data', allow_duplicate=True),
        Output('url', 'pathname', allow_duplicate=True),
        Input('base-rules-table', 'active_cell'),
        State('base-rules-table', 'derived_virtual_data'),
        prevent_initial_call=True,
    )
    def open_rule_editor(active_cell, rows):
        if not active_cell or not rows:
            return no_update, no_update, no_update, no_update, no_update, no_update, no_update
        col_id = active_cell.get('column_id', '')
        row = rows[active_cell.get('row', 0)]

        if col_id == 'run':
            return False, no_update, no_update, no_update, no_update, no_update, '/run-rules'

        meta = html.Div([
            html.Div(row.get('rule_name', 'Unnamed rule'), className='card-title-sm'),
            html.Div(f"Category: {row.get('category', 'custom')} • Severity: {row.get('severity', 'warning')} • Source: {row.get('rule_source', 'manual')}", className='card-copy')
        ])
        display_logic = str(row.get('logic_sql') or '') or logic_sql_for_rule_row(row) or row.get('rule_expression', '')
        return True, meta, row.get('rule_description', ''), display_logic, row, {'ok': False}, no_update

    @app.callback(
        Output('base-rule-editor-feedback', 'children', allow_duplicate=True),
        Output('base-rule-editor-valid-state', 'data', allow_duplicate=True),
        Input('base-rule-editor-validate-btn', 'n_clicks'),
        State('base-rule-editor-state', 'data'),
        State('base-rule-editor-description', 'value'),
        State('base-rule-editor-expression', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def validate_rule_editor(_, row, description, expression, token, warehouse_id):
        if not row:
            return dbc.Alert('No rule selected.', color='warning'), {'ok': False}
        errors = []
        if not (description or '').strip():
            errors.append('Rule description is required')
        sql_text = str(expression or '').strip()
        if not sql_text:
            errors.append('SQL logic is required')
        else:
            errors.extend(validate_sql_logic(sql_text, token or DB_TOKEN_ENV or '', warehouse_id or ''))
        if errors:
            return dbc.Alert(html.Ul([html.Li(e) for e in errors]), color='danger'), {'ok': False}
        return dbc.Alert('Rule rewrite passed SQL validation. Save is enabled for this session.', color='success'), {'ok': True}

    @app.callback(
        Output('base-rule-editor-feedback', 'children', allow_duplicate=True),
        Output('base-rule-editor-modal', 'is_open', allow_duplicate=True),
        Input('base-rule-editor-save-btn', 'n_clicks'),
        State('base-rule-editor-state', 'data'),
        State('base-rule-editor-description', 'value'),
        State('base-rule-editor-expression', 'value'),
        State('base-rule-editor-valid-state', 'data'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def save_rule_editor(_, row, description, expression, valid_state, token, warehouse_id):
        if not row:
            return dbc.Alert('No rule selected.', color='warning'), no_update
        # Always re-validate on save — never rely solely on prior validation state
        if not (description or '').strip():
            return dbc.Alert('Rule description is required.', color='danger'), no_update
        sql_text = str(expression or '').strip()
        if not sql_text:
            return dbc.Alert('SQL logic is required.', color='danger'), no_update
        sql_errors = validate_sql_logic(sql_text, token or DB_TOKEN_ENV or '', warehouse_id or '')
        if sql_errors:
            return dbc.Alert(html.Ul([html.Li(e) for e in sql_errors]), color='danger'), no_update
        ok = br_update_definition(row.get('rule_id', ''), description or '', expression or '', token or DB_TOKEN_ENV or '')
        return dbc.Alert('Rule rewrite saved.' if ok else 'Failed to save rewrite.', color='success' if ok else 'danger'), (False if ok else no_update)

    @app.callback(
        Output('base-rules-action-feedback', 'children'),
        Input('base-rules-activate-btn', 'n_clicks'),
        Input('base-rules-deactivate-btn', 'n_clicks'),
        Input('base-rules-delete-btn', 'n_clicks'),
        State('base-rules-table', 'derived_virtual_data'),
        State('base-rules-table', 'selected_rows'),
        State('session-token', 'data'),
        prevent_initial_call=True,
    )
    def update_rule_status(n_activate, n_deactivate, n_delete, rows, selected_rows, token):
        ctx = __import__('dash').callback_context
        if not rows or not selected_rows:
            return dbc.Alert('Select one or more base rules first.', color='warning')
        selected_rule_ids = [rows[i]['rule_id'] for i in selected_rows if i < len(rows)]
        trig = ctx.triggered[0]['prop_id']
        if 'base-rules-activate-btn' in trig:
            count, msg = br_set_active(selected_rule_ids, True, token or DB_TOKEN_ENV or '')
            return dbc.Alert(f'Activated {count} rule(s).' if count else msg, color='success' if count else 'danger')
        if 'base-rules-deactivate-btn' in trig:
            count, msg = br_set_active(selected_rule_ids, False, token or DB_TOKEN_ENV or '')
            return dbc.Alert(f'Deactivated {count} rule(s).' if count else msg, color='success' if count else 'danger')
        count, msg = br_soft_delete(selected_rule_ids, token or DB_TOKEN_ENV or '')
        return dbc.Alert(f'Deleted {count} rule(s). Related mappings were also soft-deleted.' if count else msg, color='success' if count else 'danger')
