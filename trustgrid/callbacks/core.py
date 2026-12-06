# Self-contained imports — do NOT depend on trustgrid.callbacks.common because any
# transitive failure there (pandas, plotly, ai providers, etc.) would prevent
# core's routing callback from registering and leave every page blank.
from dash import Input, Output, State, html


def register_callbacks(app):
    import sys
    print("[core] register_callbacks INVOKED", file=sys.stderr, flush=True)
    from trustgrid.routes import requirements_for_path, resolve_page

    # Routing callback intentionally REMOVED here — owned by app.py inline
    # callback to guarantee registration regardless of module import state.
    # Duplicate output to 'page-content' caused DuplicateCallback errors.

    @app.callback(
        Output('preflight-banner-container', 'children'),
        Input('url', 'pathname'),
        Input('session-token', 'data'),
        Input('session-warehouse-id', 'data'),
        Input('session-ai-provider', 'data'),
    )
    def update_preflight_banner(pathname, token, warehouse_id, ai_provider):
        try:
            from trustgrid.tg_components import pre_flight_banner
            from trustgrid.services.readiness_service import compute_readiness
            requires = requirements_for_path(pathname)
            if not requires:
                return None
            readiness = compute_readiness(
                token=token or "",
                warehouse_id=warehouse_id or "",
                ai_provider=ai_provider or "databricks",
            )
            ai_ok = any(item.get("key") == "ai" and item.get("ready")
                        for item in readiness.get("checks", []))
            return pre_flight_banner(
                requires=requires,
                token=token or "",
                warehouse_id=warehouse_id or "",
                ai_ready=ai_ok,
            )
        except BaseException as exc:
            import sys, traceback
            print(f"[preflight] {pathname} -> {type(exc).__name__}: {exc}\n"
                  f"{traceback.format_exc()}", file=sys.stderr, flush=True)
            return None  # never let banner crash blank the page

    @app.callback(
        Output('sidebar-token-status', 'children'),
        Output('sidebar-preflight-status', 'children'),
        Input('session-token', 'data'),
        Input('session-warehouse-id', 'data'),
    )
    def show_token_status(token, warehouse_id):
        from trustgrid.tg_components import sidebar_health_chip
        from trustgrid.tg_config import get_config_status
        status = get_config_status(token=token or "", warehouse_id=warehouse_id or "")
        active = status.databricks_token
        chip = sidebar_health_chip(token=token or "", warehouse_id=warehouse_id or "")
        token_section = html.Div([
            html.Div('Session status', className='sidebar-section-title'),
            html.Div('Workspace token available' if active else 'No runtime token detected',
                     className='sidebar-status-ok' if active else 'sidebar-status-warn'),
            html.Div('AI suggestions, manual runs, and monitoring buttons are gated automatically when config is incomplete.',
                     className='sidebar-status-copy'),
        ])
        return token_section, chip