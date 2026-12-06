from __future__ import annotations

import json

from dash import Input, Output, State, html, dash_table, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_config import DB_TOKEN_ENV


def _resolved_token(token):
    return (token or DB_TOKEN_ENV or "").strip()


def register_callbacks(app):
    @app.callback(
        Output('rp-grid', 'data'),
        Output('rp-feedback', 'children'),
        Input('url', 'pathname'),
        Input('rp-refresh-btn', 'n_clicks'),
        Input('discover-tabs', 'active_tab'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def load_rule_packs(pathname, _n, discover_tab, token, warehouse_id):
        if pathname == '/rule-packs':
            pass  # direct route
        elif pathname == '/discover' and discover_tab == 'tab-packs':
            pass  # discover merged surface — rule packs tab
        else:
            return no_update, no_update
        t = _resolved_token(token)
        if not t:
            return [], dbc.Alert('Set a session token in Settings to load packs.', color='warning')
        try:
            from trustgrid.services.rule_pack_service import list_packs
            packs = list_packs(token=t, warehouse_id=warehouse_id or '')
        except Exception as exc:
            return [], dbc.Alert(f'Failed to load packs: {exc}', color='danger')
        if not packs:
            return [], dbc.Alert('No packs saved yet. Packs are created when templates are promoted or via the REST API.', color='light')
        rows = []
        for p in packs:
            rows.append({
                'pack_name': p.get('pack_name', ''),
                'version': p.get('version'),
                'domain': p.get('domain', ''),
                'layer': p.get('layer', ''),
                'is_active': '✓' if p.get('is_active') else '—',
                'template_count': len(p.get('templates', []) or []),
                'created_at': str(p.get('created_at', ''))[:19],
            })
        return rows, dbc.Badge(f'{len(rows)} pack versions', color='primary', pill=True)

    @app.callback(
        Output('rp-templates-panel', 'children'),
        Input('rp-grid', 'selected_rows'),
        State('rp-grid', 'data'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def show_templates(selected_rows, grid_data, token, warehouse_id):
        if not selected_rows or len(selected_rows) != 1:
            return 'Select a single row to inspect its templates.'
        row = (grid_data or [])[selected_rows[0]]
        name = row.get('pack_name')
        version = row.get('version')
        if not name:
            return no_update
        t = _resolved_token(token)
        try:
            from trustgrid.services.rule_pack_service import list_packs
            matches = [p for p in list_packs(token=t, warehouse_id=warehouse_id or '')
                       if p.get('pack_name') == name and str(p.get('version')) == str(version)]
        except Exception as exc:
            return dbc.Alert(f'{exc}', color='danger')
        if not matches:
            return dbc.Alert('Version not found.', color='warning')
        templates = matches[0].get('templates') or []
        if not templates:
            return html.Div('No templates in this pack.', className='card-copy')
        items = []
        for t_ in templates:
            items.append(html.Div([
                html.Div(str(t_.get('template_name') or t_.get('name') or 'template'),
                         style={'fontWeight': '700', 'fontSize': '13px', 'color': '#4338CA'}),
                html.Div(str(t_.get('description') or ''),
                         style={'fontSize': '12px', 'color': '#475569'}),
                html.Pre(json.dumps(t_, indent=2)[:800],
                         style={'fontSize': '11px', 'background': '#F8FAFC',
                                'padding': '8px', 'borderRadius': '8px',
                                'marginTop': '4px', 'whiteSpace': 'pre-wrap'}),
            ], className='mb-2'))
        return html.Div(items)

    @app.callback(
        Output('rp-diff-panel', 'children'),
        Input('rp-diff-btn', 'n_clicks'),
        State('rp-grid', 'selected_rows'),
        State('rp-grid', 'data'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def compute_diff(_n, selected_rows, grid_data, token, warehouse_id):
        if not selected_rows or len(selected_rows) != 2:
            return dbc.Alert('Select exactly two rows to diff.', color='warning')
        rows = [(grid_data or [])[i] for i in selected_rows]
        if rows[0].get('pack_name') != rows[1].get('pack_name'):
            return dbc.Alert('Selected rows must be the same pack.', color='warning')
        t = _resolved_token(token)
        try:
            from trustgrid.services.rule_pack_service import list_packs, diff_packs
            all_packs = list_packs(token=t, warehouse_id=warehouse_id or '')
            a = next(p for p in all_packs
                     if p.get('pack_name') == rows[0]['pack_name']
                     and str(p.get('version')) == str(rows[0]['version']))
            b = next(p for p in all_packs
                     if p.get('pack_name') == rows[1]['pack_name']
                     and str(p.get('version')) == str(rows[1]['version']))
            # order older -> newer
            if int(a.get('version') or 0) > int(b.get('version') or 0):
                a, b = b, a
            diff = diff_packs(a, b)
        except Exception as exc:
            return dbc.Alert(f'Diff failed: {exc}', color='danger')
        if diff.get('is_identical'):
            return dbc.Alert('Versions are identical.', color='success')

        def _section(title, items, color):
            if not items:
                return None
            rows_ = []
            for it in items:
                name = str(it.get('template_name') or it.get('name') or '')
                rows_.append(html.Li(name, className='card-copy'))
            return html.Div([
                dbc.Badge(f'{title} ({len(items)})', color=color, className='me-2 mb-1'),
                html.Ul(rows_, className='pro-list'),
            ], className='mb-2')

        changed_items = []
        for c in diff.get('changed', []):
            name = str(c.get('template_name') or '')
            changed_items.append(html.Li([
                html.Strong(name + ': '),
                html.Code(f"{c.get('from', {}).get('severity', '?')} → {c.get('to', {}).get('severity', '?')}"),
            ], className='card-copy'))

        return html.Div([
            html.Div(f"v{diff.get('from_version')} → v{diff.get('to_version')}",
                     className='card-title-sm mb-2'),
            _section('Added', diff.get('added', []), 'success'),
            _section('Removed', diff.get('removed', []), 'danger'),
            html.Div([dbc.Badge('Changed', color='warning', className='me-2 mb-1'),
                      html.Ul(changed_items, className='pro-list')],
                     className='mb-2') if changed_items else None,
        ])
