from __future__ import annotations

from datetime import datetime, timezone

from dash import Input, Output, State, html, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_config import DB_TOKEN_ENV
from trustgrid.services.column_match import match_columns as _match_columns, parse_fqn as _parse_fqn


def _resolved_token(token):
    return (token or DB_TOKEN_ENV or '').strip()


def register_callbacks(app):
    @app.callback(
        Output('bt-rule-picker', 'options'),
        Output('bt-table-picker', 'options'),
        Input('url', 'pathname'),
        Input('bt-refresh-btn', 'n_clicks'),
        Input('catalog-tabs', 'active_tab'),
        Input('catalog-content-ready', 'data'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def load_pickers(pathname, _n, catalog_tab, catalog_ready, token, warehouse_id):
        if pathname == '/bulk-tag':
            pass  # direct route
        elif catalog_ready == 'tab-bulk-tag':
            pass  # catalog just rendered bulk-tag tab — guaranteed DOM-ready
        elif pathname == '/catalog' and catalog_tab == 'tab-bulk-tag':
            pass  # catalog merged surface — bulk tag tab
        else:
            return no_update, no_update
        t = _resolved_token(token)
        if not t:
            return [], []
        rule_options, table_options = [], []
        try:
            from trustgrid.tg_rules import br_list
            rules_df = br_list(t, warehouse_id=warehouse_id or '')
            if rules_df is not None and not rules_df.empty:
                for _, row in rules_df.iterrows():
                    rid = str(row.get('rule_id', ''))
                    label = f"{row.get('rule_name', rid)} · {row.get('category', row.get('rule_type', ''))}"
                    rule_options.append({'label': label, 'value': rid})
        except Exception:
            pass
        try:
            from trustgrid.tg_config import MONITOR_TABLE
            from trustgrid.tg_db import qry
            df = qry(f'SELECT DISTINCT table_fqn FROM {MONITOR_TABLE} WHERE is_monitored = true LIMIT 500',
                     t, warehouse_id or '', context='bt_monitored')
            if df is not None and not df.empty:
                table_options = [{'label': str(x), 'value': str(x)} for x in df['table_fqn'].dropna()]
        except Exception:
            pass
        return rule_options, table_options

    @app.callback(
        Output('bt-rule-meta', 'children'),
        Input('bt-rule-picker', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def show_rule_meta(rule_id, token, warehouse_id):
        if not rule_id:
            return ''
        t = _resolved_token(token)
        try:
            from trustgrid.tg_rules import br_list
            rules = br_list(t, warehouse_id=warehouse_id or '')
            if rules is None or rules.empty:
                return ''
            sel = rules[rules['rule_id'].astype(str) == str(rule_id)]
            if sel.empty:
                return ''
            row = sel.iloc[0]
            return html.Span([
                html.Strong(row.get('rule_name', '?')), ' · ',
                f"severity={row.get('severity', '?')} · category={row.get('category', '?')}",
            ])
        except Exception:
            return ''

    @app.callback(
        Output('bt-preview-grid', 'data'),
        Output('bt-preview-store', 'data'),
        Output('bt-feedback', 'children'),
        Output('bt-apply-btn', 'disabled'),
        Input('bt-preview-btn', 'n_clicks'),
        State('bt-rule-picker', 'value'),
        State('bt-table-picker', 'value'),
        State('bt-column-pattern', 'value'),
        State('bt-regex-toggle', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def preview_matches(_n, rule_id, tables, pattern, regex_toggle, token, warehouse_id):
        if not (rule_id and tables and pattern):
            return [], [], dbc.Alert('Pick rule, tables, and a column pattern.', color='warning'), True
        t = _resolved_token(token)
        if not t:
            return [], [], dbc.Alert('No session token.', color='warning'), True
        use_regex = bool(regex_toggle and 'regex' in regex_toggle)
        from trustgrid.tg_db import uc_table_details
        from trustgrid.tg_rules import map_exists
        rows: list[dict] = []
        for fqn in tables:
            try:
                details = uc_table_details(fqn, t) or {}
                cols = details.get('columns') or []
            except Exception:
                cols = []
            matched = _match_columns(cols, pattern.strip(), use_regex)
            cat, sch, tbl = _parse_fqn(fqn)
            for cname in matched:
                exists = False
                try:
                    exists = map_exists(rule_id, cat, sch, tbl, cname, t)
                except Exception:
                    pass
                rows.append({
                    'table_fqn': fqn, 'catalog_name': cat, 'schema_name': sch,
                    'table_name': tbl, 'column_name': cname,
                    'status': 'duplicate' if exists else 'new',
                })
        new_count = sum(1 for r in rows if r['status'] == 'new')
        feedback = dbc.Alert(
            f"{len(rows)} match(es) — {new_count} new, {len(rows) - new_count} already mapped.",
            color='success' if new_count else 'light',
        )
        return rows, rows, feedback, new_count == 0

    @app.callback(
        Output('bt-feedback', 'children', allow_duplicate=True),
        Input('bt-apply-btn', 'n_clicks'),
        State('bt-preview-store', 'data'),
        State('bt-rule-picker', 'value'),
        State('session-token', 'data'),
        prevent_initial_call=True,
    )
    def apply_mappings(_n, preview, rule_id, token):
        if not (preview and rule_id):
            return dbc.Alert('Run preview first.', color='warning')
        t = _resolved_token(token)
        if not t:
            return dbc.Alert('No session token.', color='warning')
        new_rows = [r for r in preview if r.get('status') == 'new']
        if not new_rows:
            return dbc.Alert('Nothing new to apply.', color='info')
        now = datetime.now(timezone.utc).isoformat()
        payload = []
        for r in new_rows:
            payload.append({
                'rule_id': rule_id,
                'catalog_name': r['catalog_name'],
                'schema_name': r['schema_name'],
                'table_name': r['table_name'],
                'column_name': r['column_name'],
                'mapping_status': 'active',
                'assigned_at': now,
                'assigned_by': 'bulk_tag_wizard',
                'notes': 'Created via /bulk-tag wizard',
            })
        try:
            from trustgrid.tg_rules import map_bulk_create
            ok_count, errors = map_bulk_create(payload, t)
        except Exception as exc:
            return dbc.Alert(f'Bulk create failed: {exc}', color='danger')
        if errors and ok_count:
            return dbc.Alert(f'Created {ok_count}, skipped {len(errors)} ({errors[0]}).', color='warning')
        if errors:
            return dbc.Alert(f'No mappings created. First error: {errors[0]}', color='danger')
        return dbc.Alert(f'Created {ok_count} mapping(s).', color='success')
