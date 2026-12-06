from __future__ import annotations

from dash import Input, Output, State, html, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_components import kpi_card
from trustgrid.tg_config import DB_TOKEN_ENV


def register_callbacks(app):
    @app.callback(
        Output('ad2-table-picker', 'options'),
        Input('url', 'pathname'),
        Input('ad2-refresh-btn', 'n_clicks'),
        Input('discover-tabs', 'active_tab'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def load_monitored_tables(pathname, _n, discover_tab, token, warehouse_id):
        if pathname == '/auto-discovery':
            pass  # direct route
        elif pathname == '/discover' and discover_tab in ('tab-auto', None):
            pass  # discover merged surface — auto-discovery tab (default)
        else:
            return no_update
        t = (token or DB_TOKEN_ENV or '').strip()
        if not t:
            return []
        try:
            from trustgrid.tg_config import MONITOR_TABLE
            from trustgrid.tg_db import qry
            df = qry(f'SELECT DISTINCT table_fqn FROM {MONITOR_TABLE} WHERE is_monitored = true LIMIT 500',
                     t, warehouse_id or '', context='ad2_monitored')
            if df is None or df.empty:
                return []
            return [{'label': str(x), 'value': str(x)} for x in df['table_fqn'].dropna()]
        except Exception:
            return []

    @app.callback(
        Output('ad2-kpi-tables', 'children'),
        Output('ad2-kpi-new', 'children'),
        Output('ad2-kpi-dup', 'children'),
        Output('ad2-kpi-promo', 'children'),
        Output('ad2-results-grid', 'data'),
        Output('ad2-feedback', 'children'),
        Input('ad2-run-btn', 'n_clicks'),
        State('ad2-table-picker', 'value'),
        State('ad2-auto-promote', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State('session-ai-provider', 'data'),
        State('session-ai-databricks-mode', 'data'),
        State('session-ai-serving-endpoint', 'data'),
        State('session-ai-gateway-url', 'data'),
        State('session-ai-gateway-model', 'data'),
        prevent_initial_call=True,
    )
    def run_cycle(n_clicks, picked_tables, auto_promote, token, warehouse_id,
                  ai_provider, ai_mode, ai_endpoint, ai_gw_url, ai_gw_model):
        if not n_clicks:
            return (no_update,) * 6
        t = (token or DB_TOKEN_ENV or '').strip()
        if not t:
            return (
                kpi_card('Tables scanned', 0, '🗂️', 'primary'),
                kpi_card('New suggestions', 0, '✨', 'success'),
                kpi_card('Duplicates skipped', 0, '⏭️', 'secondary'),
                kpi_card('Auto-promoted', 0, '🤖', 'warning'),
                [],
                dbc.Alert('No token — set one in Settings.', color='warning'),
            )
        try:
            from trustgrid.services.runtime_context import resolve_ai_call_config
            cfg = resolve_ai_call_config(
                session_token=token,
                session_ai_provider=ai_provider,
                session_ai_databricks_mode=ai_mode,
                session_ai_serving_endpoint=ai_endpoint,
                session_ai_gateway_url=ai_gw_url,
                session_ai_gateway_model=ai_gw_model,
            )
            from trustgrid.services.auto_discovery_service import run_auto_discovery_cycle
            summary = run_auto_discovery_cycle(
                token=t,
                warehouse_id=warehouse_id or '',
                table_fqns=list(picked_tables or []),
                auto_promote=bool(auto_promote and 'on' in auto_promote),
                ai_provider=cfg.provider,
                ai_endpoint=cfg.endpoint,
                ai_gateway_url=cfg.gateway_url,
                ai_mode=cfg.databricks_mode,
            )
        except Exception as exc:
            return (
                kpi_card('Tables scanned', 0, '🗂️', 'primary'),
                kpi_card('New suggestions', 0, '✨', 'success'),
                kpi_card('Duplicates skipped', 0, '⏭️', 'secondary'),
                kpi_card('Auto-promoted', 0, '🤖', 'warning'),
                [],
                dbc.Alert(f'Cycle failed: {exc}', color='danger'),
            )

        rows = []
        for r in summary.get('results', []):
            rows.append({
                'table_fqn': r.get('table_fqn', ''),
                'suggested_count': r.get('suggested_count', 0),
                'new_count': r.get('new_count', 0),
                'duplicate_count': r.get('duplicate_count', 0),
                'promoted_count': r.get('promoted_count', 0),
                'error': (r.get('error') or '')[:120],
            })

        feedback = dbc.Alert([
            html.Strong(f"Scanned {summary.get('tables_scanned', 0)} table(s). "),
            html.Span(f"{summary.get('total_new', 0)} new suggestion(s), "
                      f"{summary.get('total_duplicate', 0)} duplicate(s), "
                      f"{summary.get('total_promoted', 0)} auto-promoted."),
        ], color='success' if not summary.get('errors') else 'warning')

        return (
            kpi_card('Tables scanned', summary.get('tables_scanned', 0), '🗂️', 'primary'),
            kpi_card('New suggestions', summary.get('total_new', 0), '✨', 'success'),
            kpi_card('Duplicates skipped', summary.get('total_duplicate', 0), '⏭️', 'secondary'),
            kpi_card('Auto-promoted', summary.get('total_promoted', 0), '🤖', 'warning'),
            rows,
            feedback,
        )
