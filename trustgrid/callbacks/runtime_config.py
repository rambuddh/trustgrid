from trustgrid.callbacks.common import *
from trustgrid.tg_components import readiness_center_card
from trustgrid.services.readiness_service import compute_readiness
from trustgrid.services.runtime_secret_service import alias_ref, describe_aliases, register_secret, resolve_runtime_value


def _scope_rows():
    aliases = describe_aliases().get("aliases", [])
    if not aliases:
        return html.Div("No scope variables saved yet.", className="card-copy")
    data = []
    for row in aliases:
        data.append(
            {
                "Alias": row.get("alias", ""),
                "Type": row.get("secret_type", ""),
                "Source": row.get("source", ""),
                "Loaded": "Yes" if row.get("is_loaded") else "No",
                "Preview": row.get("masked_value", ""),
                "Temporary": "Yes" if row.get("temporary") else "No",
            }
        )
    return dash_table.DataTable(
        data=data,
        columns=[{"name": c, "id": c} for c in data[0].keys()],
        page_size=8,
        style_table={"overflowX": "auto"},
    )


def register_callbacks(app):
    @app.callback(
        Output("scope-save-msg", "children"),
        Output("scope-variable-table", "children"),
        Output("session-secret-aliases", "data"),
        Input("scope-save-btn", "n_clicks"),
        State("scope-alias-input", "value"),
        State("scope-type-input", "value"),
        State("scope-value-input", "value"),
        State("session-secret-aliases", "data"),
        prevent_initial_call=True,
    )
    def save_scope_variable(_n, alias_name, secret_type, secret_value, current_aliases):
        alias_name = (alias_name or "").strip()
        secret_value = (secret_value or "").strip()
        if not alias_name or not secret_value:
            return dbc.Alert("Alias name and value are required.", color="warning"), _scope_rows(), current_aliases or []
        register_secret(
            alias_name,
            secret_value,
            secret_type=secret_type or "secret",
            source="session",
            description="Saved from Settings UI",
        )
        aliases = sorted(set((current_aliases or []) + [alias_name]))
        return dbc.Alert(
            f"Saved runtime alias {alias_name}. Value remains in server memory only.",
            color="success",
        ), _scope_rows(), aliases

    @app.callback(
        Output("admin-warehouse-dropdown", "options"),
        Output("admin-runtime-config-msg", "children", allow_duplicate=True),
        Input("admin-fetch-warehouses-btn", "n_clicks"),
        State("session-token", "data"),
        prevent_initial_call=True,
    )
    def fetch_sql_warehouses(_n, token):
        warehouses = list_sql_warehouses(token or "")
        if not warehouses:
            return [], dbc.Alert(
                "No SQL warehouses found or access failed. Check host, token alias, and permissions.",
                color="warning",
            )
        options = [{"label": f"{w['name']} ({w['state']})", "value": w["id"]} for w in warehouses]
        return options, dbc.Alert(f"Loaded {len(options)} SQL warehouse(s).", color="success")

    @app.callback(
        Output("session-warehouse-id", "data"),
        Output("admin-runtime-config-msg", "children", allow_duplicate=True),
        Input("admin-save-warehouse-btn", "n_clicks"),
        State("admin-warehouse-dropdown", "value"),
        prevent_initial_call=True,
    )
    def save_active_warehouse(_n, warehouse_id):
        wid = (warehouse_id or "").strip()
        if not wid:
            return no_update, dbc.Alert("Select a warehouse first.", color="warning")
        register_secret(
            "sql_warehouse_id",
            wid,
            secret_type="warehouse",
            source="session",
            description="Active SQL warehouse",
        )
        return alias_ref("sql_warehouse_id"), dbc.Alert(
            "Active SQL warehouse saved for this session.",
            color="success",
        )

    @app.callback(
        Output("session-token", "data"),
        Output("admin-runtime-config-msg", "children", allow_duplicate=True),
        Input("admin-save-token-btn", "n_clicks"),
        State("admin-token-input", "value"),
        prevent_initial_call=True,
    )
    def save_admin_token(_n, token_value):
        tok = (token_value or "").strip()
        if not tok:
            return no_update, dbc.Alert("Please enter a token.", color="warning")
        register_secret(
            "databricks_token",
            tok,
            secret_type="token",
            source="session",
            description="Databricks runtime token",
        )
        return alias_ref("databricks_token"), dbc.Alert(
            "Databricks token alias loaded into runtime memory.",
            color="success",
        )

    @app.callback(
        Output("admin-session-token-status", "children"),
        Input("session-token", "data"),
    )
    def show_session_token_status(token):
        loaded = bool((token or "").strip())
        return dbc.Badge(
            "Runtime token alias loaded" if loaded else "No runtime token alias",
            color="success" if loaded else "warning",
        )

    @app.callback(
        Output("settings-readiness-center", "children"),
        Output("scope-variable-table", "children", allow_duplicate=True),
        Input("url", "pathname"),
        Input("session-token", "data"),
        Input("session-warehouse-id", "data"),
        Input("session-ai-provider", "data"),
        Input("session-ai-databricks-mode", "data"),
        prevent_initial_call="initial_duplicate",
    )
    def refresh_readiness(_pathname, token, warehouse_id, ai_provider, ai_mode):
        readiness = compute_readiness(
            token=token or "",
            warehouse_id=warehouse_id or "",
            ai_provider=ai_provider or "databricks",
            ai_mode=ai_mode or "serving_endpoint",
        )
        return readiness_center_card(readiness), _scope_rows()

    # ── TG storage: save catalog/schema + auto_create flag to config.yaml ──
    @app.callback(
        Output("cfg-trustgrid-yaml-msg", "children"),
        Input("cfg-save-trustgrid-yaml-btn", "n_clicks"),
        State("cfg-trustgrid-catalog-input", "value"),
        State("cfg-trustgrid-schema-input", "value"),
        State("cfg-trustgrid-auto-create", "value"),
        prevent_initial_call=True,
    )
    def save_tg_storage(_n, catalog, schema, auto_create):
        from trustgrid.tg_config import save_config_yaml, LOCAL_MODE, RUNTIME_OVERRIDES
        catalog = (catalog or "").strip()
        schema = (schema or "").strip()
        if not catalog or not schema:
            return dbc.Alert("Catalog and schema are required.", color="warning")
        updates = {
            "catalog": catalog,
            "schema": schema,
            "tg_auto_create_tables": bool(auto_create and "on" in auto_create),
        }
        ok = save_config_yaml(updates)
        if not ok:
            return dbc.Alert(
                "Failed to write config.yaml — check filesystem permissions or PyYAML availability.",
                color="danger",
            )
        RUNTIME_OVERRIDES["catalog"] = catalog
        RUNTIME_OVERRIDES["schema"] = schema
        mode_note = "local mode — changes loaded on next app restart." if LOCAL_MODE \
            else "Dynamic changes applied! Tables will use new config immediately."
        auto_note = "Tables will be auto-created on next boot." if updates["tg_auto_create_tables"] \
            else "Auto-create is OFF — missing tables surface as TABLE_NOT_FOUND until bootstrapped."
        return dbc.Alert([
            html.Strong("Saved. "),
            html.Div([
                html.Span("Active target: ", style={"fontWeight": 600}),
                html.Code(f"{catalog}.{schema}", style={"fontSize": "12px"}),
            ], className="mb-1"),
            html.Span(f"{mode_note} {auto_note}"),
        ], color="success")

    # ── Engineer Mode: persist toggle to config.yaml ───────────────────────
    @app.callback(
        Output("cfg-engineer-msg", "children"),
        Input("cfg-save-engineer-btn", "n_clicks"),
        State("cfg-engineer-mode", "value"),
        prevent_initial_call=True,
    )
    def save_engineer_mode(_n, toggle_value):
        from trustgrid.tg_config import save_config_yaml
        engineer_on = bool(toggle_value and "on" in toggle_value)
        ok = save_config_yaml({"engineer_mode": engineer_on})
        if not ok:
            return dbc.Alert(
                "Failed to write config.yaml — check filesystem / PyYAML.",
                color="danger",
            )
        msg = ("Engineer Mode is ON. Restart picks it up; scheduler will "
               "auto-promote high-confidence rules and route threshold "
               "breaches to Slack/Jira.") if engineer_on else (
               "Engineer Mode is OFF. Restart picks it up; AI runs in "
               "advisory mode only — operators must approve each action.")
        return dbc.Alert(msg, color="success" if engineer_on else "info")

    # ── Bootstrap now: run DDL immediately using current session token ────
    @app.callback(
        Output("cfg-bootstrap-msg", "children"),
        Input("cfg-bootstrap-now-btn", "n_clicks"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def bootstrap_now(_n, token, warehouse_id):
        t = (token or DB_TOKEN_ENV or "").strip()
        w = (warehouse_id or "").strip()
        if not t:
            return dbc.Alert(
                "No runtime token — set one above before bootstrapping.",
                color="warning",
            )
        if not w:
            return dbc.Alert(
                "No SQL warehouse selected — fetch & save a warehouse first.",
                color="warning",
            )
        try:
            from trustgrid.tg_rules import bootstrap_tables
            bootstrap_tables(token=t, warehouse_id=w)
        except Exception as exc:
            return dbc.Alert(f"Bootstrap failed: {exc}", color="danger")
        from trustgrid.tg_config import TG_CATALOG, TG_SCHEMA
        return dbc.Alert(
            f"Bootstrap run against {TG_CATALOG}.{TG_SCHEMA}. "
            "Missing tables (if permission allowed) are now created.",
            color="success",
        )
