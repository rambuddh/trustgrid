from trustgrid.callbacks.common import DB_TOKEN_ENV, db_error_page, empty_state
from trustgrid.services.policy_service import list_policies, upsert_policy


from dash import Input, Output, State, html, no_update, dash_table
import dash_bootstrap_components as dbc

def register_callbacks(app):
    @app.callback(
        Output('policy-save-feedback', 'children'),
        Input('policy-save-btn', 'n_clicks'),
        State('policy-table-fqn', 'value'),
        State('policy-frequency', 'value'),
        State('policy-execution-mode', 'value'),
        State('policy-trigger-mode', 'value'),
        State('policy-custom-cron', 'value'),
        State('policy-workflow-name', 'value'),
        State('policy-cluster-id', 'value'),
        State('policy-slack-channel', 'value'),
        State('policy-flags', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def save_policy(_, table_fqn, frequency, execution_mode, trigger_mode, custom_cron, workflow_name, cluster_id, slack_channel, flags, token, warehouse_id):
        if not (table_fqn or "").strip():
            return dbc.Alert("Table FQN is required.", color="warning")

        payload = {
            "table_fqn": table_fqn,
            "frequency": frequency or "daily",
            "execution_mode": execution_mode or "sql_warehouse",
            "trigger_mode": trigger_mode or "schedule",
            "custom_cron": custom_cron or "",
            "workflow_name": workflow_name or "",
            "cluster_id": cluster_id or "",
            "slack_channel": slack_channel or "",
            "is_active": "active" in (flags or []),
            "notify_on_failure": "notify" in (flags or []),
        }
        ok = upsert_policy(payload, token or DB_TOKEN_ENV or "", warehouse_id or "")
        return dbc.Alert("Policy saved." if ok else "Failed to save policy.", color="success" if ok else "danger")

    @app.callback(
        Output('policy-table-panel', 'children'),
        Input('url', 'pathname'),
        Input('policy-save-btn', 'n_clicks'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def load_policies(pathname, _n, token, warehouse_id):
        if pathname != '/policies':
            return no_update

        df = list_policies(token or DB_TOKEN_ENV or "", warehouse_id or "")
        if df.empty:
            return empty_state("No execution policies yet", "Create one for an active QA table.")

        tbl = dash_table.DataTable(
            data=df.fillna("").to_dict("records"),
            columns=[{"name": c.replace("_", " ").title(), "id": c} for c in df.columns],
            page_size=12,
            style_table={"overflowX": "auto"},
        )
        return html.Div(tbl, className="surface-card fade-in")