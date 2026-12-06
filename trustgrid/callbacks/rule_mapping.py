from trustgrid.callbacks.common import *

def register_callbacks(app):
    @app.callback(
        Output('rule-map-modal', 'is_open'),
        Input('base-rules-map-btn', 'n_clicks'),
        Input('rule-map-cancel-btn', 'n_clicks'),
        Input('rule-map-save-btn', 'n_clicks'),
        State('rule-map-modal', 'is_open'),
        prevent_initial_call=True,
    )
    def toggle_rule_map_modal(n_open, n_cancel, n_save, is_open):
        ctx = __import__('dash').callback_context
        trig = ctx.triggered[0]['prop_id']
        if 'base-rules-map-btn' in trig:
            return True
        return False
    
    @app.callback(
        Output('base-rules-action-feedback', 'children', allow_duplicate=True),
        Input('rule-map-save-btn', 'n_clicks'),
        State('rule-map-draft-table', 'data'),
        State('session-token', 'data'),
        prevent_initial_call=True,
    )
    def create_rule_mappings(_, draft_rows, token):
        if not draft_rows:
            return dbc.Alert('No mapping draft rows to save.', color='warning')

        mappings = []
        for row in draft_rows:
            if not all([
                row.get('rule_id'),
                row.get('catalog_name'),
                row.get('schema_name'),
                row.get('table_name'),
                row.get('column_name'),
            ]):
                continue
            mappings.append({
                'rule_id': row.get('rule_id'),
                'catalog_name': row.get('catalog_name'),
                'schema_name': row.get('schema_name'),
                'table_name': row.get('table_name'),
                'column_name': row.get('column_name'),
                'notes': row.get('notes', 'Mapped from Rules page'),
                'override_severity': None,
            })

        if not mappings:
            return dbc.Alert('No valid mappings to save.', color='warning')

        count, errors = map_bulk_create(mappings, token or DB_TOKEN_ENV or '')
        if count:
            return dbc.Alert(
                f'Created {count} mapping(s). Open Mappings page and click Refresh.',
                color='success'
            )
        return dbc.Alert(
            'No mappings were created.' + (f' Errors: {"; ".join(errors[:3])}' if errors else ''),
            color='danger'
        )

    @app.callback(
        Output('rule-map-catalog', 'options'),
        Output('rule-map-catalog', 'value'),
        Output('rule-map-load-feedback', 'children'),
        Input('rule-map-load-btn', 'n_clicks'),
        Input('base-rules-map-btn', 'n_clicks'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def load_rulemap_catalogs(_load_clicks, _open_clicks, token, warehouse_id):
        t = (token or DB_TOKEN_ENV or '').strip()
        if not t:
            return [], None, dbc.Alert('No Databricks token available.', color='warning')

        cats = uc_catalogs(t, warehouse_id=warehouse_id or '')
        if not cats:
            return [], None, dbc.Alert('No catalogs returned. Check Unity Catalog permissions.', color='danger')

        opts = [{'label': c, 'value': c} for c in cats]
        return opts, None, dbc.Alert(f'{len(cats)} catalog(s) loaded.', color='success', duration=3000)

    @app.callback(
        Output('rule-map-schema', 'options'),
        Output('rule-map-schema', 'value'),
        Input('rule-map-catalog', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def load_rule_map_schemas(catalog, token, warehouse_id):
        if not catalog:
            return [], None
        schemas = uc_schemas(catalog, (token or DB_TOKEN_ENV or '').strip(),
                             warehouse_id=warehouse_id or '')
        return [{'label': s, 'value': s} for s in schemas], None

    @app.callback(
        Output('rule-map-table', 'options'),
        Output('rule-map-table', 'value'),
        Input('rule-map-schema', 'value'),
        State('rule-map-catalog', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def load_rule_map_tables(schema, catalog, token, warehouse_id):
        if not schema or not catalog:
            return [], None
        tables = uc_tables(catalog, schema, (token or DB_TOKEN_ENV or '').strip(),
                           warehouse_id=warehouse_id or '')
        return [{'label': t, 'value': t} for t in tables], None

    @app.callback(
        Output('rule-map-columns', 'options'),
        Output('rule-map-columns', 'value'),
        Input('rule-map-table', 'value'),
        State('rule-map-catalog', 'value'),
        State('rule-map-schema', 'value'),
        State('session-token', 'data'),
    )
    def load_rule_map_columns(table, catalog, schema, token):
        if not table or not catalog or not schema:
            return [], []
        fqn = f'{catalog}.{schema}.{table}'
        cols = uc_columns(fqn, token or DB_TOKEN_ENV or '')
        options = [{'label': c['name'], 'value': c['name']} for c in cols]
        return options, []

    @app.callback(
        Output('rule-map-draft-table', 'data'),
        Input('base-rules-map-btn', 'n_clicks'),
        State('base-rules-table', 'derived_virtual_data'),
        State('base-rules-table', 'selected_rows'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def preload_rule_map_drafts(_, rows, selected_rows, token, warehouse_id):
        if not rows or not selected_rows:
            return []

        selected_rule_ids = [rows[i]['rule_id'] for i in selected_rows if i < len(rows)]
        selected_rule_names = {
            rows[i]['rule_id']: rows[i].get('rule_name', '')
            for i in selected_rows if i < len(rows)
        }

        t = token or DB_TOKEN_ENV or ''
        drafts = []

        try:
            sugg = suggestions_list(t, warehouse_id=warehouse_id or '')
            if not sugg.empty:
                sugg = sugg[sugg.get('approval_status', '').astype(str).isin(['approved', 'activated', 'review', 'valid'])]
                for rid in selected_rule_ids:
                    rname = selected_rule_names.get(rid, '')
                    matched = sugg[sugg.get('rule_name', '').astype(str) == str(rname)]
                    for _, row in matched.iterrows():
                        fqn = str(row.get('session_context', '') or '')
                        parts = fqn.split('.')
                        if len(parts) == 3 and row.get('column_name'):
                            drafts.append({
                                'rule_id': rid,
                                'rule_name': rname,
                                'catalog_name': parts[0],
                                'schema_name': parts[1],
                                'table_name': parts[2],
                                'column_name': row.get('column_name'),
                                'notes': 'Preloaded from suggestion history',
                            })
        except Exception:
            pass    

        deduped = []
        seen = set()
        for d in drafts:
            key = (d['rule_id'], d['catalog_name'], d['schema_name'], d['table_name'], d['column_name'])
            if key in seen:
                continue
            seen.add(key)
            deduped.append(d)   

        return deduped

    @app.callback(
        Output('rule-map-draft-table', 'data', allow_duplicate=True),
        Output('rule-map-draft-feedback', 'children'),
        Input('rule-map-add-draft-btn', 'n_clicks'),
        State('rule-map-draft-table', 'data'),
        State('base-rules-table', 'derived_virtual_data'),
        State('base-rules-table', 'selected_rows'),
        State('rule-map-catalog', 'value'),
        State('rule-map-schema', 'value'),
        State('rule-map-table', 'value'),
        State('rule-map-columns', 'value'),
        prevent_initial_call=True,
    )
    def add_rule_map_drafts(_, draft_rows, rows, selected_rows, catalog, schema, table, columns):
        draft_rows = draft_rows or []
        if not rows or not selected_rows:
            return draft_rows, dbc.Alert('Select one or more rules first.', color='warning')
        if not all([catalog, schema, table]) or not columns:
            return draft_rows, dbc.Alert('Choose catalog, schema, table, and one or more columns.', color='warning')

        selected_rule_ids = [rows[i]['rule_id'] for i in selected_rows if i < len(rows)]
        selected_rule_names = {rows[i]['rule_id']: rows[i].get('rule_name', '') for i in selected_rows if i < len(rows)}

        existing = {
            (r.get('rule_id'), r.get('catalog_name'), r.get('schema_name'), r.get('table_name'), r.get('column_name'))
            for r in draft_rows
        }

        added = 0
        for rule_id in selected_rule_ids:
            for col in columns:
                key = (rule_id, catalog, schema, table, col)
                if key in existing:
                    continue
                draft_rows.append({
                    'rule_id': rule_id,
                    'rule_name': selected_rule_names.get(rule_id, ''),
                    'catalog_name': catalog,
                    'schema_name': schema,
                    'table_name': table,
                    'column_name': col,
                    'notes': 'Added from mapping modal',
                })
                existing.add(key)
                added += 1

        return draft_rows, dbc.Alert(f'Added {added} mapping draft row(s).', color='success' if added else 'warning')
