from __future__ import annotations

from dash import Input, Output, State, html, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_config import DB_TOKEN_ENV


def register_callbacks(app):
    @app.callback(
        Output('explorer-scan-feedback', 'children'),
        Output('explorer-scan-results', 'children'),
        Input('explorer-scan-ai-btn', 'n_clicks'),
        State('session-selected-table', 'data'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State('session-ai-provider', 'data'),
        State('session-ai-databricks-mode', 'data'),
        State('session-ai-serving-endpoint', 'data'),
        State('session-ai-gateway-url', 'data'),
        State('session-ai-gateway-model', 'data'),
        prevent_initial_call=True,
    )
    def scan_with_ai(n_clicks, selected_table, token, warehouse_id,
                     ai_provider, ai_mode, ai_endpoint, ai_gw_url, ai_gw_model):
        if not n_clicks:
            return no_update, no_update
        if not selected_table:
            return dbc.Alert('Pick a table on the left first.', color='warning'), no_update
        t = (token or DB_TOKEN_ENV or '').strip()
        if not t:
            return dbc.Alert('No session token.', color='warning'), no_update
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
            from trustgrid.services.auto_discovery_service import discover_for_table
            result = discover_for_table(
                str(selected_table),
                token=t,
                warehouse_id=warehouse_id or '',
                auto_promote=False,
                ai_provider=cfg.provider,
                ai_endpoint=cfg.endpoint,
                ai_gateway_url=cfg.gateway_url,
                ai_mode=cfg.databricks_mode,
            )
        except Exception as exc:
            return dbc.Alert(f'Scan failed: {exc}', color='danger'), no_update

        if result.error:
            return dbc.Alert(f'Scan error: {result.error}', color='danger'), no_update

        feedback = dbc.Alert([
            html.Strong(f'{result.suggested_count} suggestion(s) from AI · '),
            html.Span(f"{result.new_count} new (queued for review), "
                      f"{result.duplicate_count} duplicate(s) skipped."),
        ], color='success' if result.new_count else 'info')

        if not result.samples:
            return feedback, html.Div('No new candidates — table looks well-covered.',
                                      className='card-copy text-muted')

        items = []
        for s in result.samples[:8]:
            items.append(html.Li([
                dbc.Badge(str(s.get('severity', 'warning')).upper(),
                          color='danger' if s.get('severity') == 'critical' else 'warning',
                          className='me-2'),
                html.Code(str(s.get('rule_name', ''))),
                html.Span(f" · column={s.get('column_name', '?')} · score={s.get('score', 0):.2f}",
                          className='text-muted ms-1', style={'fontSize': '12px'}),
            ], className='card-copy mb-1'))
        return feedback, html.Div([
            html.Div('Top candidates queued (review in Recommendations / Rule Studio):',
                     className='card-title-sm mb-1', style={'fontSize': '12px'}),
            html.Ul(items, className='pro-list'),
        ])
