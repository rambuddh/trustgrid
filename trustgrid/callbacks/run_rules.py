from datetime import datetime, timezone
import json
import dash_bootstrap_components as dbc
import pandas as pd
from dash import Input, Output, State, dash_table, html, no_update

from trustgrid.tg_components import empty_state, kpi_card
from trustgrid.tg_config import DB_TOKEN_ENV
from trustgrid.tg_execution import resolve_scope_resolution, run_history, run_scope_options
from trustgrid.services.execution_service import execute_request, remove_runs, sync_workflow_run_status


def _filter_options_by_values(options, allowed_values):
    allowed = set(str(x) for x in (allowed_values or []))
    return [opt for opt in (options or []) if str(opt.get("value")) in allowed]


def _status_to_progress(status: str):
    s = str(status or "").lower()
    if s in {"queued", "pending_execute"}:
        return 25, "warning"
    if s in {"running", "in_progress"}:
        return 65, "info"
    if s == "completed":
        return 100, "success"
    if s == "partial_success":
        return 100, "warning"
    if s in {"failed", "error", "trigger_failed", "submission_failed"}:
        return 100, "danger"
    return 10, "secondary"


def _build_run_state(
    run_id: str = "",
    status: str = "",
    compute_mode: str = "",
    polling_enabled: bool = False,
    external_run_id: str = "",
    status_message: str = "",
):
    return {
        "run_id": run_id or "",
        "status": status or "",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "compute_mode": compute_mode or "",
        "polling_enabled": bool(polling_enabled),
        "external_run_id": external_run_id or "",
        "status_message": status_message or "",
    }

def register_callbacks(app):

    # 1. Load dropdown options on page entry
    @app.callback(
        Output('run-rules-table-dropdown', 'options'),
        Output('run-rules-table-dropdown', 'value'),
        Output('run-rules-all-rule-opts', 'data'),
        Output('run-rules-all-mapping-opts', 'data'),
        Output('run-rules-selected-table-hint', 'children'),
        Input('url', 'pathname'),
        Input('monitor-tabs', 'active_tab'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State('session-selected-table', 'data'),
    )
    def load_run_scope_options(pathname, monitor_tab, token, warehouse_id, selected_table):
        if pathname == '/run-rules':
            pass  # direct route
        elif pathname in ('/monitor', '/') and monitor_tab == 'tab-run':
            pass  # monitor merged surface — run tab active
        else:
            return no_update, no_update, no_update, no_update, no_update
        rule_opts, mapping_opts, table_opts = run_scope_options(token or DB_TOKEN_ENV or '', warehouse_id or '')
        selected_table = str(selected_table or '').strip()
        option_values = {str(item.get('value')) for item in (table_opts or [])}
        value = [selected_table] if selected_table and selected_table in option_values else []
        hint = f'Loaded working dataset from Explorer: {selected_table}' if value else 'Select one or more onboarded datasets to execute QA checks.'
        return table_opts, value, rule_opts, mapping_opts, hint

    # 2. Auto-resolve scope
    @app.callback(
        Output('run-rules-mapping-dropdown', 'options'),
        Output('run-rules-mapping-dropdown', 'value'),
        Output('run-rules-rule-dropdown', 'options'),
        Output('run-rules-rule-dropdown', 'value'),
        Output('run-rules-scope-summary', 'children'),
        Input('run-rules-table-dropdown', 'value'),
        State('run-rules-run-mode', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State('run-rules-all-rule-opts', 'data'),
        State('run-rules-all-mapping-opts', 'data'),
    )
    def auto_resolve_scope(table_fqns, run_mode, token, warehouse_id, all_rule_opts, all_mapping_opts):
        if not table_fqns:
            return all_mapping_opts or [], [], all_rule_opts or [], [], html.Div()
        t = token or DB_TOKEN_ENV or ""
        try:
            scope = resolve_scope_resolution(token=t, warehouse_id=warehouse_id or "", run_mode=run_mode or "single_table", selected_table_fqns=table_fqns)
        except Exception as e:
            return all_mapping_opts or [], [], all_rule_opts or [], [], dbc.Alert(f"Scope error: {e}", color="warning")

        sel_maps = scope.get("selected_mapping_ids", [])
        sel_rules = scope.get("selected_rule_ids", [])
        tc, mc, rc = scope.get('table_count', 0), scope.get('mapping_count', 0), scope.get('rule_count', 0)

        if mc == 0 and rc == 0:
            summary = dbc.Alert("⚠️ No active mappings/rules for these table(s). Check Mappings and Rules pages.", color="warning", className="mb-0 mt-2")
        else:
            summary = html.Div([
                dbc.Row([
                    dbc.Col(html.Div([html.Span(str(tc), style={"fontWeight": "800", "fontSize": "18px", "color": "#4F46E5"}), html.Span(" tables", className="text-muted ms-1", style={"fontSize": "12px"})]), md=4),
                    dbc.Col(html.Div([html.Span(str(mc), style={"fontWeight": "800", "fontSize": "18px", "color": "#0EA5E9"}), html.Span(" mappings", className="text-muted ms-1", style={"fontSize": "12px"})]), md=4),
                    dbc.Col(html.Div([html.Span(str(rc), style={"fontWeight": "800", "fontSize": "18px", "color": "#16A34A"}), html.Span(" rules", className="text-muted ms-1", style={"fontSize": "12px"})]), md=4),
                ], className="g-2"),
            ], className="surface-subtle mt-2", style={"padding": "10px 14px", "borderRadius": "12px"})

        return (
            _filter_options_by_values(all_mapping_opts or [], sel_maps), sel_maps,
            _filter_options_by_values(all_rule_opts or [], sel_rules), sel_rules,
            summary,
        )

    # 3. Show/hide compute config panels via Collapse
    @app.callback(
        Output('run-rules-notebook-config-collapse', 'is_open'),
        Output('run-rules-cluster-config-collapse', 'is_open'),
        Output('run-rules-compute-extra', 'children'),
        Input('run-rules-compute-mode', 'value'),
    )
    def toggle_compute_panels(compute_mode):
        if compute_mode == 'workflow_job':
            return True, False, dbc.Alert("Workflow Job — enter Job ID below. Parameters auto-generated from scope.", color="light", className="mb-0")
        if compute_mode == 'pyspark_cluster':
            return False, True, dbc.Alert("PySpark Cluster — enter cluster ID below.", color="light", className="mb-0")
        return False, False, dbc.Alert("SQL Warehouse — executes immediately.", color="light", className="mb-0")

    # trustgrid/callbacks/run_rules.py:97-126
    @app.callback(
        Output("run-rules-job-params", "value"),
        Output("run-rules-job-id", "value"),
        Input("run-rules-compute-mode", "value"),
        Input("run-rules-run-mode", "value"),
        Input("run-rules-table-dropdown", "value"),
        Input("run-rules-mapping-dropdown", "value"),
        Input("run-rules-rule-dropdown", "value"),
        State("run-rules-job-id", "value"),
        State("session-warehouse-id", "data"),
        State("url", "pathname"),
        prevent_initial_call=True,
    )
    def auto_fill_job_params(
        compute_mode,
        run_mode,
        tables,
        mappings,
        rules,
        current_job_id,
        warehouse_id,
        pathname,
    ):
        if pathname not in ("/run-rules", "/monitor", "/"):
            return no_update, no_update

        # keep job id untouched unless you explicitly decide to derive it
        preserved_job_id = current_job_id or ""
    
        if compute_mode != "workflow_job":
            return no_update, preserved_job_id
    
        if not tables and not mappings and not rules:
            return "", preserved_job_id
    
        payload = {
            "run_mode": run_mode or "table",
            "table_fqns": ",".join(tables or []),
            "mapping_ids": ",".join(str(x) for x in (mappings or [])),
            "rule_ids": ",".join(str(x) for x in (rules or [])),
        }
        return json.dumps(payload, indent=2), preserved_job_id

    # 5. Preview
    @app.callback(
        Output('run-rules-preview-panel', 'children'),
        Input('run-rules-preview-btn', 'n_clicks'),
        State('run-rules-run-mode', 'value'),
        State('run-rules-table-dropdown', 'value'),
        State('run-rules-mapping-dropdown', 'value'),
        State('run-rules-rule-dropdown', 'value'),
        State('run-rules-compute-mode', 'value'),
        State('run-rules-job-id', 'value'),
        prevent_initial_call=True,
    )
    def preview_run(_n, run_mode, tables, mappings, rules, compute_mode, job_id):
        tc, mc, rc = len(tables or []), len(mappings or []), len(rules or [])
        if tc == 0 and mc == 0 and rc == 0:
            return dbc.Alert("Nothing to preview — select scope first.", color="warning")
        backend = {"sql_warehouse": "SQL Warehouse", "workflow_job": f"Workflow Job (ID: {job_id or 'not set'})", "pyspark_cluster": "PySpark Cluster"}.get(compute_mode, compute_mode)
        return html.Div([
            html.Div("Execution preview", className="card-title-sm mb-2"),
            html.Div([
                html.Div([html.Div("Backend", className="config-key"), dbc.Badge(backend, color="primary", className="status-chip")], className="config-row"),
                html.Div([html.Div("Tables", className="config-key"), dbc.Badge(str(tc), color="info", className="status-chip")], className="config-row"),
                html.Div([html.Div("Mappings", className="config-key"), dbc.Badge(str(mc), color="info", className="status-chip")], className="config-row"),
                html.Div([html.Div("Rules", className="config-key"), dbc.Badge(str(rc), color="info", className="status-chip")], className="config-row"),
            ], className="config-grid"),
        ], className="surface-card tight fade-in mt-2")

    # 6. Run history
    @app.callback(
        Output('run-kpis', 'children'),
        Output('run-history-panel', 'children'),
        Input('run-history-refresh-btn', 'n_clicks'),
        Input('url', 'pathname'),
        Input('monitor-tabs', 'active_tab'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def refresh_run_history(_, pathname, monitor_tab, token, warehouse_id):
        if pathname == '/run-rules':
            pass  # direct route
        elif pathname in ('/monitor', '/') and monitor_tab == 'tab-run':
            pass  # monitor merged surface — run tab active
        else:
            return no_update, no_update
        df = run_history(token or DB_TOKEN_ENV or '', warehouse_id or '')
        if df.empty:
            return html.Div(), empty_state('No runs yet', 'Execute a run to see history here.')

        kpis = dbc.Row([
            dbc.Col(kpi_card('Runs', len(df), '▶️', 'primary'), md=3),
            dbc.Col(kpi_card('Completed', int((df.get('status', '') == 'completed').sum()), '✅', 'success'), md=3),
            dbc.Col(kpi_card('Queued', int((df.get('status', '').isin(['queued', 'pending_execute'])).sum()), '⏳', 'warning'), md=3),
            dbc.Col(kpi_card('Failed checks', int(df.get('failed_checks', 0).fillna(0).sum()), '⛔', 'danger'), md=3),
        ], className='g-3 mb-3')


        table_df = df[
            ['run_id', 'run_mode', 'requested_at', 'status', 'total_checks', 'passed_checks', 'failed_checks', 'compute_mode']
        ].fillna('')        

        tbl = dash_table.DataTable(
            id='run-history-table',
            data=table_df.to_dict('records'),
            columns=[{'name': c.replace('_', ' ').title(), 'id': c} for c in table_df.columns],
            row_selectable='multi',
            selected_rows=[],
            style_table={'overflowX': 'auto'},
            style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700', 'border': '1px solid #E2E8F0'},
            style_cell={'backgroundColor': '#FFFFFF', 'color': '#334155', 'border': '1px solid #F1F5F9', 'fontSize': '12px', 'padding': '10px 12px'},
            style_data_conditional=[
                {'if': {'row_index': 'odd'}, 'backgroundColor': '#F8FAFC'},
                {'if': {'filter_query': '{status} = queued || {status} = pending_execute'}, 'backgroundColor': '#FFFBEB', 'color': '#92400E'},
                {'if': {'filter_query': '{status} = stale_queue || {status} = cancelled || {status} = removed'}, 'backgroundColor': '#F8FAFC', 'color': '#64748B'},
                {'if': {'filter_query': '{status} = failed || {status} = error || {status} = trigger_failed'}, 'backgroundColor': '#FEF2F2', 'color': '#991B1B'},
            ],
            page_size=12,
        )
        return kpis, html.Div(tbl, className='surface-card fade-in')

    @app.callback(
        Output('run-rules-feedback', 'children', allow_duplicate=True),
        Input('run-history-remove-btn', 'n_clicks'),
        State('run-history-table', 'derived_virtual_data'),
        State('run-history-table', 'selected_rows'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def remove_selected_runs(_n, rows, selected_rows, token, warehouse_id):
        if not rows or not selected_rows:
            return dbc.Alert("Select one or more completed/queued runs first.", color="warning")    

        selected = [rows[i] for i in selected_rows if i < len(rows)]
        run_ids = [str(r.get("run_id", "")).strip() for r in selected if r.get("run_id")]
        statuses = {str(r.get("status", "")).lower() for r in selected} 

        blocked = statuses.intersection({"running", "in_progress"})
        if blocked:
            return dbc.Alert("Active runs cannot be removed.", color="warning") 

        count, msg = remove_runs(token or DB_TOKEN_ENV or "", warehouse_id or "", run_ids)
        return dbc.Alert(msg, color="success" if count else "danger")

    # 7. Execute run — reads job_id directly from the visible Input
    @app.callback(
        Output('run-rules-feedback', 'children', allow_duplicate=True),
        Output('run-rules-current-run-id', 'data'),
        Output('run-rules-run-state', 'data', allow_duplicate=True),
        Output('run-rules-toast-area', 'children'),
        Output('run-rules-progress-interval', 'disabled', allow_duplicate=True),
        Input('run-rules-run-btn', 'n_clicks'),
        State('run-rules-run-mode', 'value'),
        State('run-rules-rule-dropdown', 'value'),
        State('run-rules-mapping-dropdown', 'value'),
        State('run-rules-table-dropdown', 'value'),
        State('run-rules-compute-mode', 'value'),
        State('run-rules-job-id', 'value'),
        State('run-rules-notebook-path', 'value'),
        State('run-rules-job-params', 'value'),
        State('run-rules-cluster-id', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def run_manual_rules(_, run_mode, rule_ids, mapping_ids, table_fqns, compute_mode,
                         job_id, notebook_path, job_params, cluster_id, token, warehouse_id):
        t = token or DB_TOKEN_ENV or ""
        compute_mode = (compute_mode or "sql_warehouse").strip()
        run_mode = (run_mode or "table").strip()
    
        if not (table_fqns or mapping_ids or rule_ids):
            return (
                dbc.Alert("Select at least one table, mapping, or rule.", color="warning"),
                None,
                {},
                html.Div(),
                True,
            )
    
        if compute_mode == "workflow_job" and not str(job_id or "").strip():
            return (
                dbc.Alert("Databricks Job ID is required for Workflow Job mode.", color="warning"),
                None,
                {},
                html.Div(),
                True,
            )
    
        if compute_mode == "pyspark_cluster" and not str(cluster_id or "").strip():
            return (
                dbc.Alert("Cluster ID is required for PySpark Cluster mode.", color="warning"),
                None,
                {},
                html.Div(),
                True,
            )
    
        if compute_mode == "workflow_job" and str(job_params or "").strip():
            try:
                json.loads(job_params)
            except Exception as e:
                return (
                    dbc.Alert(f"Job parameters must be valid JSON: {e}", color="warning"),
                    None,
                    {},
                    html.Div(),
                    True,
                )
    
        scope_params = {
            "run_mode": run_mode or "table",
            "table_fqns": ",".join(table_fqns or []),
            "mapping_ids": ",".join(str(x) for x in (mapping_ids or [])),
            "rule_ids": ",".join(str(x) for x in (rule_ids or [])),
            "warehouse_id": warehouse_id or "",
        }
    
        effective_job_params = job_params or ""
        if compute_mode == "workflow_job" and not effective_job_params.strip():
            effective_job_params = json.dumps(scope_params)
    
        request = {
            "run_mode": run_mode,
            "selected_rule_ids": rule_ids or [],
            "selected_mapping_ids": mapping_ids or [],
            "selected_table_fqns": table_fqns or [],
            "execution_mode": compute_mode or "sql_warehouse",
            "job_id": (job_id or "").strip(),
            "workflow_name": (job_id or "").strip(),
            "notebook_path": notebook_path or "",
            "job_params": effective_job_params,
            "cluster_id": (cluster_id or "").strip(),
        }
    
        try:
            result = execute_request(t, warehouse_id or "", request)
        except Exception as e:
            toast = dbc.Toast(
                str(e),
                header="Run Failed",
                icon="danger",
                duration=6000,
                is_open=True,
                style={"position": "fixed", "top": 20, "right": 20, "zIndex": 9999},
            )
            return dbc.Alert(f"Run failed: {e}", color="danger"), None, {}, toast, True
    
        message = "Run triggered."
        run_id = None
        color = "success"
        poll = False
        status = ""
    
        external_run_id = ""
        status_message = ""
        if isinstance(result, dict):
            message = result.get("message") or message
            run_id = result.get("run_id")
            status = str(result.get("status", "") or "")
            external_run_id = str(result.get("external_run_id", "") or "")
            status_message = str(result.get("status_message", "") or "")    
            if status in ("failed", "error", "trigger_failed", "submission_failed"):
                color = "danger"
            elif status in ("queued", "pending_execute"):
                color = "info"
                poll = True
    
        run_state = _build_run_state(
            run_id=run_id or "",
            status=status,
            compute_mode=compute_mode,
            polling_enabled=poll,
            external_run_id=external_run_id,
            status_message=status_message,
        )

        toast = dbc.Toast(
            message,
            header="Run" if color != "danger" else "Error",
            icon=color,
            duration=5000,
            is_open=True,
            style={"position": "fixed", "top": 20, "right": 20, "zIndex": 9999},
        )
        return dbc.Alert(message, color=color), run_id, run_state, toast, not poll

    @app.callback(
        Output('run-progress-panel', 'children'),
        Output('run-rules-progress-interval', 'disabled', allow_duplicate=True),
        Output('run-rules-run-state', 'data', allow_duplicate=True),
        Input('run-rules-progress-interval', 'n_intervals'),
        Input('run-rules-run-state', 'data'),
        Input('run-status-check-btn', 'n_clicks'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def show_current_progress(_n, run_state, _manual_check, token, warehouse_id):
        run_state = run_state or {}
        current_run_id = str(run_state.get("run_id") or "").strip() 

        if not current_run_id:
            return html.Div(), True, run_state  

        t = token or DB_TOKEN_ENV or ""
        wid = warehouse_id or ""    

        try:
            sync_result = sync_workflow_run_status(t, wid, current_run_id)
        except Exception as exc:
            sync_result = {"ok": False, "message": str(exc)}    

        df = run_history(t, wid)
        if df.empty:
            updated = dict(run_state)
            updated["polling_enabled"] = False
            return html.Div(), True, updated    

        cur = df[df['run_id'].astype(str) == current_run_id]
        active_df = df[df['status'].astype(str).isin(['queued', 'pending_execute', 'running', 'in_progress'])]  

        updated_state = dict(run_state)
        if not cur.empty:
            current_row = cur.iloc[0]
            updated_state["status"] = str(current_row.get("status", "") or "")
            updated_state["compute_mode"] = str(current_row.get("compute_mode", "") or "")
            updated_state["external_run_id"] = str(current_row.get("external_run_id", "") or "")
            updated_state["status_message"] = str(current_row.get("status_message", "") or "")  

        if not cur.empty:
            active_df = pd.concat([cur, active_df]).drop_duplicates(subset=['run_id'])  

        current_status = str(updated_state.get("status", "")).lower()
        if current_status in {"completed", "partial_success"}:
            prog, color = 100, "success"
        elif current_status in {"failed", "error", "trigger_failed", "submission_failed"}:
            prog, color = 100, "danger"
        elif current_status in {"running", "in_progress"}:
            prog, color = 70, "info"
        else:
            prog, color = 25, "warning" 

        header = html.Div([
            html.Div("Current workflow status", className="card-title-sm"),
            dbc.Badge(current_status.replace("_", " ").title() or "Unknown", color=color, className="status-chip"),
        ], className="d-flex justify-content-between align-items-center mb-2")  

        detail_rows = [
            html.Div([html.Span("Run ID", className="config-key"), html.Span(current_run_id, className="card-copy")], className="config-row"),
            html.Div([html.Span("Databricks run ID", className="config-key"), html.Span(str(updated_state.get("external_run_id") or "-"), className="card-copy")],   className="config-row"),
            html.Div([html.Span("Message", className="config-key"), html.Span(str(updated_state.get("status_message") or (sync_result.get("message") if isinstance(sync_result, dict)    else "") or "-"), className="card-copy")], className="config-row"),
        ]   

        panel = html.Div([
            header,
            dbc.Progress(
                value=prog,
                color=color,
                striped=current_status in {'queued', 'pending_execute', 'running', 'in_progress'},
                animated=current_status in {'queued', 'pending_execute', 'running', 'in_progress'},
                style={"height": "10px"},
                className="mb-3",
            ),
            html.Div(detail_rows, className="config-grid"),
        ], className='surface-card tight fade-in')  

        still_running = current_status in {'queued', 'pending_execute', 'running', 'in_progress'}
        updated_state["polling_enabled"] = still_running
        return panel, not still_running, updated_state