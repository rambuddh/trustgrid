from trustgrid.callbacks.common import *
from trustgrid.tg_components import session_readiness_panel

def register_callbacks(app):

    # ── Toggle open/close ─────────────────────────────────────────────────────
    @app.callback(Output('admin-readiness-modal', 'is_open'),
                  Input('open-admin-readiness-modal', 'n_clicks'),
                  State('admin-readiness-modal', 'is_open'),
                  prevent_initial_call=True)
    def toggle_admin_readiness_modal(n1, is_open):
        return not is_open if n1 else is_open

    @app.callback(Output('admin-feature-modal', 'is_open'),
                  Input('open-admin-feature-modal', 'n_clicks'),
                  State('admin-feature-modal', 'is_open'),
                  prevent_initial_call=True)
    def toggle_admin_feature_modal(n1, is_open):
        return not is_open if n1 else is_open

    @app.callback(Output('admin-ai-modal', 'is_open'),
                  Input('open-admin-ai-modal', 'n_clicks'),
                  Input('admin-ai-close-btn', 'n_clicks'),
                  State('admin-ai-modal', 'is_open'),
                  prevent_initial_call=True)
    def toggle_admin_ai_modal(n1, n2, is_open):
        return not is_open if (n1 or n2) else is_open

    # ── Populate readiness modals (env-var snapshot) when they open ─────────────
    @app.callback(
        Output('admin-readiness-modal-body', 'children'),
        Input('admin-readiness-modal', 'is_open'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def populate_admin_readiness_modal(is_open, token, warehouse_id):
        if not is_open:
            return no_update
        from trustgrid.tg_components import config_status_banner
        return config_status_banner(token=token or "", warehouse_id=warehouse_id or "")

    # ── Populate dynamic body when feature modal opens ────────────────────────
    @app.callback(
        Output('admin-feature-modal-body', 'children'),
        Input('admin-feature-modal', 'is_open'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State('session-ai-provider', 'data'),
        State('session-ai-databricks-mode', 'data'),
        State('session-ai-serving-endpoint', 'data'),
        State('session-ai-gateway-url', 'data'),
        State('session-ai-gateway-model', 'data'),
        prevent_initial_call=True,
    )
    def populate_admin_feature_modal(is_open, token, warehouse_id, ai_provider,
                                     ai_mode, serving_endpoint, gateway_url, gateway_model):
        if not is_open:
            return no_update
        return session_readiness_panel(
            token=token or "",
            warehouse_id=warehouse_id or "",
            ai_provider=ai_provider or "databricks",
            ai_mode=ai_mode or "serving_endpoint",
            serving_endpoint=serving_endpoint or "",
            gateway_url=gateway_url or "",
            gateway_model=gateway_model or "",
        )

    @app.callback(
        Output('cred-help-modal', 'is_open'),
        Input('open-cred-help-modal', 'n_clicks'),
        Input('cred-help-close-btn', 'n_clicks'),
        State('cred-help-modal', 'is_open'),
        prevent_initial_call=True,
    )
    def toggle_cred_help_modal(_open, _close, is_open):
        return not is_open

    # ── SQL test ──────────────────────────────────────────────────────────────
    @app.callback(
        Output("admin-sql-test-result", "children"),
        Input("admin-test-sql-btn", "n_clicks"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def test_sql_from_admin(_n, token, warehouse_id):
        ok, msg = test_sql_connection(token=token or "", warehouse_id=warehouse_id or "")
        return dbc.Alert(msg, color="success" if ok else "danger")

