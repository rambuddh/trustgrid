"""
trustgrid/callbacks/cross_table_rules.py
Callbacks for the Cross-Table Rules page.
"""
from __future__ import annotations

from dash import Input, Output, State, no_update, html, dash_table
import dash_bootstrap_components as dbc

from trustgrid.tg_config import C


def _selection_plan(catalogs, schemas):
    catalogs = [str(c).strip() for c in (catalogs or []) if str(c).strip()]
    schemas = [str(s).strip() for s in (schemas or []) if str(s).strip()]
    grouped: dict[str, list[str]] = {catalog: [] for catalog in catalogs}
    for item in schemas:
        if "." not in item:
            continue
        catalog, schema = item.split('.', 1)
        grouped.setdefault(catalog, [])
        if schema not in grouped[catalog]:
            grouped[catalog].append(schema)
    return [{"catalog": catalog, "schemas": grouped.get(catalog, [])} for catalog in sorted(grouped)]


def _selection_summary(catalogs, schemas) -> str:
    plan = _selection_plan(catalogs, schemas)
    if not plan:
        return ""
    parts = []
    for item in plan:
        schemas_part = ", ".join(item.get("schemas") or []) or "(all selected later)"
        parts.append(f"{item['catalog']}: {schemas_part}")
    return "Selections: " + " | ".join(parts)


def register_callbacks(app):

    # NOTE: ct-load-feedback is owned by load_tables below — do NOT also write
    # to it here.  Two callbacks sharing the same Input(ct-load-btn,n_clicks)
    # AND the same allow_duplicate output produced identical Dash hash IDs,
    # which crashed dash-renderer with "Duplicate callback outputs" and
    # blocked every callback (including routing) from dispatching.
    @app.callback(
        Output("ct-catalog", "options"),
        Input("ct-load-btn", "n_clicks"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def load_catalogs(_, token, warehouse_id):
        from trustgrid.tg_db import uc_catalogs
        try:
            cats = uc_catalogs(token or "", warehouse_id=warehouse_id or "")
            return [{"label": c, "value": c} for c in cats]
        except Exception:
            return []

    @app.callback(
        Output("ct-schema", "options"),
        Output("ct-schema", "value"),
        Output("ct-selection-summary", "children", allow_duplicate=True),
        Input("ct-catalog", "value"),
        State("ct-schema", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def load_schemas(catalogs, current_schemas, token, warehouse_id):
        if not catalogs:
            return [], [], ""
        if isinstance(catalogs, str):
            catalogs = [catalogs]
        if isinstance(current_schemas, str):
            current_schemas = [current_schemas]
        from trustgrid.tg_db import uc_schemas
        seen = set()
        opts = []
        valid_values = []
        for catalog in catalogs:
            try:
                schemas = uc_schemas(catalog, token or "", warehouse_id=warehouse_id or "")
            except Exception:
                schemas = []
            for schema in schemas:
                key = f"{catalog}.{schema}"
                if key in seen:
                    continue
                seen.add(key)
                opts.append({"label": key, "value": key})
        opts = sorted(opts, key=lambda x: x["label"])
        allowed = {opt["value"] for opt in opts}
        for value in current_schemas or []:
            if value in allowed:
                valid_values.append(value)
        return opts, valid_values, _selection_summary(catalogs, valid_values)

    @app.callback(
        Output("ct-tables-selector", "options"),
        Output("ct-gp-table", "options"),
        Output("ct-parent-table", "options"),
        Output("ct-child-table", "options"),
        Output("ct-load-feedback", "children", allow_duplicate=True),
        Output("ct-selection-plan-store", "data"),
        Output("ct-selection-summary", "children", allow_duplicate=True),
        Input("ct-load-btn", "n_clicks"),
        State("ct-catalog", "value"),
        State("ct-schema", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call='initial_duplicate',
    )
    def load_tables(_, selected_catalogs, selected_schemas, token, warehouse_id):
        if not selected_schemas:
            msg = dbc.Alert("Select one or more catalog.schema values first.", color="warning", duration=3000)
            return [], [], [], [], msg, [], _selection_summary(selected_catalogs or [], [])
        if isinstance(selected_catalogs, str):
            selected_catalogs = [selected_catalogs]
        if isinstance(selected_schemas, str):
            selected_schemas = [selected_schemas]
        from trustgrid.tg_db import uc_tables
        opts = []
        for catalog_schema in selected_schemas:
            if "." not in str(catalog_schema):
                continue
            catalog, schema = str(catalog_schema).split('.', 1)
            try:
                tables = uc_tables(catalog, schema, token or "", warehouse_id=warehouse_id or "")
            except Exception:
                tables = []
            for table in tables:
                fqn = f"{catalog}.{schema}.{table}"
                opts.append({"label": fqn, "value": fqn})
        opts = sorted({o['value']: o for o in opts}.values(), key=lambda x: x['label'])
        feedback = dbc.Alert(
            f"Loaded {len(opts)} table(s) across {len(selected_schemas)} schema selection(s).",
            color="info",
            duration=3000,
        )
        plan = _selection_plan(selected_catalogs or [], selected_schemas or [])
        summary = _selection_summary(selected_catalogs or [], selected_schemas or [])
        return opts, opts, opts, opts, feedback, plan, summary

    @app.callback(
        Output("ct-fk-graph-panel", "children"),
        Output("ct-fk-graph-store", "data"),
        Output("ct-fk-suggestions-container", "children"),
        Output("ct-fk-suggestions-store", "data"),
        Output("ct-approve-fk-btn", "disabled"),
        Input("ct-discover-fk-btn", "n_clicks"),
        State("ct-tables-selector", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def discover_fks(_, selected_tables, token, warehouse_id):
        if not selected_tables or len(selected_tables) < 2:
            return dbc.Alert("Select at least 2 tables first.", color="warning"), {}, [], [], True

        from trustgrid.services.fk_lineage_service import get_fk_graph, fk_graph_to_join_hints, discover_fk_candidates
        try:
            graph = get_fk_graph(selected_tables, token or "", warehouse_id or "")
            candidates = discover_fk_candidates(selected_tables, token or "", warehouse_id or "")
        except Exception as exc:
            return dbc.Alert(f"FK discovery failed: {exc}", color="danger"), {}, [], [], True

        hints = fk_graph_to_join_hints(graph)
        if not hints:
            panel = dbc.Alert(
                "No declared FK relationships detected. AI/heuristic discovery suggestions are shown below for review.",
                color="info",
            )
        else:
            panel = html.Div([
                html.Ul([html.Li(h, className="card-copy") for h in hints]),
                html.Div(f"Found {len(hints)} FK edge(s).", className="card-copy text-success"),
            ])

        approvable_idx = [idx for idx, c in enumerate(candidates) if c.get('source') in ('inferred', 'heuristic')]
        if candidates:
            suggestions_ui = [
                html.Div("Review FK candidates", className="card-title-sm mb-2"),
                dash_table.DataTable(
                    id='ct-fk-review-table',
                    data=candidates,
                    row_selectable='multi',
                    selected_rows=approvable_idx,
                    columns=[
                        {"name": "Source", "id": "source_table"},
                        {"name": "Source Column", "id": "source_column"},
                        {"name": "Ref Table", "id": "ref_table"},
                        {"name": "Ref Column", "id": "ref_column"},
                        {"name": "Discovery", "id": "source"},
                        {"name": "Confidence", "id": "confidence"},
                        {"name": "Evidence", "id": "evidence"},
                    ],
                    style_table={"overflowX": "auto"},
                    style_cell={"fontSize": "12px", "padding": "8px", "whiteSpace": "normal"},
                    style_header={"backgroundColor": C["bg2"], "fontWeight": "700"},
                )
            ]
        else:
            suggestions_ui = [dbc.Alert("No FK candidates found from constraints, stored declarations, or data inference.", color='warning')]

        return panel, graph, suggestions_ui, candidates, not bool(approvable_idx)

    @app.callback(
        Output('ct-approve-fk-feedback', 'children'),
        Input('ct-approve-fk-btn', 'n_clicks'),
        State('ct-fk-review-table', 'derived_virtual_data'),
        State('ct-fk-review-table', 'selected_rows'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def approve_fk_suggestions(_, rows, selected_rows, token, warehouse_id):
        if not rows or not selected_rows:
            return dbc.Alert('Select one or more FK suggestions first.', color='warning')
        from trustgrid.services.fk_lineage_service import save_fk_declaration
        saved = 0
        for idx in selected_rows:
            if idx >= len(rows):
                continue
            row = rows[idx]
            if row.get('source') not in ('inferred', 'heuristic'):
                continue
            ok = save_fk_declaration(
                row.get('source_table', ''),
                row.get('source_column', ''),
                row.get('ref_table', ''),
                row.get('ref_column', ''),
                token or '',
                warehouse_id=warehouse_id or '',
                constraint_name=row.get('constraint_name') or '',
                created_by='approved_fk_review',
            )
            if ok:
                saved += 1
        color = 'success' if saved else 'warning'
        msg = f'Saved {saved} FK declaration(s) to the Delta table for future reuse.' if saved else 'No FK suggestions were saved.'
        return dbc.Alert(msg, color=color, duration=4000)

    @app.callback(
        Output("ct-save-fk-feedback", "children"),
        Input("ct-save-fk-btn", "n_clicks"),
        State("ct-custom-fk-source", "value"),
        State("ct-custom-fk-ref", "value"),
        State("ct-custom-fk-name", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def save_custom_fk(_, source_str, ref_str, cname, token, warehouse_id):
        if not source_str or not ref_str:
            return dbc.Alert("Both source and reference are required.", color="warning")

        def _parse(s):
            parts = (s or "").strip().rsplit(".", 1)
            if len(parts) != 2:
                return None, None
            return parts[0], parts[1]

        src_table, src_col = _parse(source_str)
        ref_table, ref_col = _parse(ref_str)
        if not all([src_table, src_col, ref_table, ref_col]):
            return dbc.Alert("Use format catalog.schema.table.column", color="warning")

        from trustgrid.services.fk_lineage_service import save_fk_declaration
        try:
            ok = save_fk_declaration(src_table, src_col, ref_table, ref_col,
                                     token or "", warehouse_id=warehouse_id or '', constraint_name=cname or "")
            if ok:
                return dbc.Alert(f"FK saved: {src_table}.{src_col} → {ref_table}.{ref_col}",
                                 color="success", duration=4000)
            return dbc.Alert("Save failed — check logs.", color="danger")
        except Exception as exc:
            return dbc.Alert(f"Error: {exc}", color="danger")

    @app.callback(
        Output("ct-rules-table-container", "children"),
        Output("ct-generated-rules-store", "data"),
        Output("ct-generate-feedback", "children"),
        Output("ct-save-btn", "disabled"),
        Input("ct-generate-btn", "n_clicks"),
        State("ct-tables-selector", "value"),
        State("ct-gp-table", "value"),
        State("ct-parent-table", "value"),
        State("ct-child-table", "value"),
        State("ct-gp-pk", "value"),
        State("ct-parent-pk", "value"),
        State("ct-child-pk", "value"),
        State("ct-launch-date-col", "value"),
        State("ct-gp-fk-in-parent", "value"),
        State("ct-parent-fk-in-child", "value"),
        State("ct-gp-fk-in-child", "value"),
        State("ct-business-context", "value"),
        State("ct-fk-graph-store", "data"),
        State("session-token", "data"),
        State("session-ai-provider", "data"),
        State("session-ai-serving-endpoint", "data"),
        State("session-ai-databricks-mode", "data"),
        State("session-ai-gateway-url", "data"),
        State("session-ai-gateway-model", "data"),
        State("ai-config", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def generate_rules(
        _, selected_tables, gp_table, parent_table, child_table,
        gp_pk, parent_pk, child_pk, launch_date_col,
        gp_fk_in_parent, parent_fk_in_child, gp_fk_in_child,
        business_context, fk_graph, token,
        session_provider, session_endpoint,
        session_ai_mode, session_gw_url, session_gw_model,
        ai_cfg, warehouse_id,
    ):
        if not selected_tables or len(selected_tables) < 2:
            return no_update, no_update, dbc.Alert("Select at least 2 tables.", color="warning"), True

        from trustgrid.services.runtime_context import resolve_ai_call_config
        ai = resolve_ai_call_config(
            session_token=token,
            session_ai_provider=session_provider,
            session_ai_databricks_mode=session_ai_mode,
            session_ai_serving_endpoint=session_endpoint,
            session_ai_gateway_url=session_gw_url,
            session_ai_gateway_model=session_gw_model,
            ai_cfg=ai_cfg,
        )

        if gp_table and parent_table and child_table and gp_table in (selected_tables or []) and parent_table in (selected_tables or []) and child_table in (selected_tables or []):
            from trustgrid.services.ai_cross_table_service import generate_hierarchy_rules
            try:
                rules = generate_hierarchy_rules(
                    grandparent_fqn=gp_table,
                    parent_fqn=parent_table,
                    child_fqn=child_table,
                    token=ai.api_key,
                    warehouse_id=warehouse_id or "",
                    gp_pk=gp_pk or "",
                    p_pk=parent_pk or "",
                    c_pk=child_pk or "",
                    gp_fk_in_parent=gp_fk_in_parent or "",
                    p_fk_in_child=parent_fk_in_child or "",
                    gp_fk_in_child=gp_fk_in_child or "",
                    launch_date_col=launch_date_col or "launch_date",
                    **ai.as_kwargs(),
                )
            except Exception as exc:
                return no_update, no_update, dbc.Alert(f"AI generation failed: {exc}", color="danger"), True
        else:
            from trustgrid.services.ai_cross_table_service import generate_cross_table_rules
            try:
                rules = generate_cross_table_rules(
                    table_fqns=selected_tables,
                    token=ai.api_key,
                    warehouse_id=warehouse_id or "",
                    business_context=business_context or "",
                    **ai.as_kwargs(),
                )
            except Exception as exc:
                return no_update, no_update, dbc.Alert(f"AI generation failed: {exc}", color="danger"), True

        if not rules:
            return no_update, no_update, dbc.Alert("AI returned no rules. Try adding more business context.", color="warning"), True

        for r in rules:
            r["review_action"] = "keep" if not r.get("validation_errors") else "reject"
            r["has_errors"] = bool(r.get("validation_errors"))

        table = dash_table.DataTable(
            id="ct-review-table",
            data=rules,
            columns=[
                {"name": "Rule Name", "id": "rule_name", "editable": True},
                {"name": "Category", "id": "rule_category"},
                {"name": "Severity", "id": "severity"},
                {"name": "Confidence", "id": "confidence"},
                {"name": "Full SQL", "id": "full_sql", "editable": True},
                {"name": "Errors", "id": "validation_errors"},
                {"name": "Action", "id": "review_action", "presentation": "dropdown"},
            ],
            editable=True,
            dropdown={"review_action": {"options": [{"label": "Keep", "value": "keep"}, {"label": "Reject", "value": "reject"}] }},
            style_table={"overflowX": "auto"},
            style_header={"backgroundColor": C["bg2"], "fontWeight": "700", "border": f"1px solid {C['border']}"},
            style_cell={"fontSize": "12px", "padding": "8px", "whiteSpace": "normal", "textAlign": "left"},
        )
        return table, rules, dbc.Alert(f"Generated {len(rules)} cross-table rule(s).", color="success", duration=3000), False

    @app.callback(
        Output("ct-save-feedback", "children"),
        Input("ct-save-btn", "n_clicks"),
        State("ct-review-table", "data"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def save_rules(_, rows, token, warehouse_id):
        if not rows:
            return dbc.Alert("No rules to save.", color="warning")
        from trustgrid.tg_rules import br_create
        from trustgrid.services.cross_table_rule_service import save_cross_table_rule
        tok = token or ""
        wid = warehouse_id or ""
        saved = 0
        for row in rows:
            if row.get("review_action") != "keep":
                continue
            sql = (row.get("full_sql") or "").strip()
            if not sql:
                continue
            rule_id = br_create({
                "rule_name": row.get("rule_name", "cross_table_rule"),
                "rule_type": "cross_table",
                "category": "cross_table",
                "rule_expression": sql,
                "rule_description": row.get("rule_description", ""),
                "severity": row.get("severity", "warning"),
                "rule_source": "ai_cross_table",
                "confidence_score": float(row.get("confidence") or 0.7),
            }, tok)
            try:
                save_cross_table_rule(
                    rule_name=row.get("rule_name", "cross_table_rule"),
                    rule_description=row.get("rule_description", ""),
                    full_sql=sql,
                    token=tok,
                    warehouse_id=wid,
                    severity=row.get("severity", "warning"),
                    rule_id=rule_id or "",
                )
            except Exception:
                pass
            saved += 1
        return dbc.Alert(f"Saved {saved} cross-table rule(s).", color="success")

    @app.callback(
        Output("ct-existing-rules-panel", "children"),
        Input("ct-refresh-btn", "n_clicks"),
        Input("ct-save-feedback", "children"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=False,
    )
    def load_existing_rules(_, __, token, warehouse_id):
        from trustgrid.services.cross_table_rule_service import list_cross_table_rules
        try:
            df = list_cross_table_rules(token or "", warehouse_id=warehouse_id or "")
        except Exception:
            df = None
        if df is None or df.empty:
            from trustgrid.tg_components import empty_state
            return empty_state("No cross-table rules saved yet.", "Generate rules above and save them here.")
        rows = df.to_dict(orient="records")
        return dash_table.DataTable(
            data=rows,
            columns=[
                {"name": "Rule Name", "id": "rule_name"},
                {"name": "Category", "id": "category"},
                {"name": "Severity", "id": "severity"},
                {"name": "Involved Tables", "id": "involved_tables"},
                {"name": "Active", "id": "is_active"},
                {"name": "Created", "id": "created_at"},
            ],
            style_table={"overflowX": "auto"},
            style_header={"backgroundColor": C["bg2"], "fontWeight": "700"},
            style_cell={"fontSize": "12px", "padding": "8px", "whiteSpace": "normal"},
            page_size=10,
        )

    @app.callback(
        Output("ct-hierarchy-collapse", "is_open"),
        Output("ct-toggle-hierarchy-btn", "children"),
        Input("ct-toggle-hierarchy-btn", "n_clicks"),
        State("ct-hierarchy-collapse", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_hierarchy(_, is_open):
        new_state = not is_open
        label = "Hide hierarchy mode" if new_state else "Show hierarchy mode"
        return new_state, label
