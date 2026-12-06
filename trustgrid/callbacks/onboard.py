from trustgrid.callbacks.common import *

from trustgrid.tg_db import (
    uc_catalogs,
    uc_schemas,
    uc_tables,
    uc_table_details,
    uc_table_tags,
    uc_column_tags,
    qry,
)
from trustgrid.tg_rules import ai_save_suggestion
from trustgrid.tg_profile import build_profile_from_table_details
import json


def _safe_ai_generate_rules(table_fqn: str, columns: list, sample_rows: list, user_context: str = "",
                            token: str = "", warehouse_id: str = "") -> list[dict]:
    try:
        from trustgrid.tg_ai import ai_suggest_rules_for_table
        from trustgrid.tg_profile import build_profile_from_table_details
        from trustgrid.tg_db import uc_table_details, uc_table_tags, uc_column_tags

        t = token or DB_TOKEN_ENV or ""
        wh = warehouse_id or ""
        details = uc_table_details(table_fqn, t)
        ttags = uc_table_tags(table_fqn, t, wh)
        ctags = uc_column_tags(table_fqn, t, wh)
        profile = build_profile_from_table_details(table_fqn, details, table_tags=ttags, column_tags=ctags)
        profile.sample_rows = sample_rows

        return ai_suggest_rules_for_table(
            profile=profile,
            context=user_context or "",
            token=t,
        )
    except Exception as exc:
        print("[onboard] AI grounding generation failed, falling back to heuristic:", exc)

    suggestions = []
    for col in columns or []:
        col_name = str(col.get("name", "")).strip()
        col_type = str(col.get("type", col.get("data_type", ""))).lower().strip()
        if not col_name:
            continue

        if "id" in col_name.lower():
            suggestions.append({
                "rule_name": f"{col_name}_not_null",
                "column_name": col_name,
                "severity": "critical",
                "confidence_score": 0.78,
                "rule_description": f"{col_name} should never be null",
                "logic_sql": f"SELECT * FROM {table_fqn} WHERE {col_name} IS NULL",
                "rule_type": "not_null",
                "approval_status": "review",
                "session_context": table_fqn,
            })

        if any(t in col_type for t in ["int", "bigint", "double", "float", "decimal"]):
            suggestions.append({
                "rule_name": f"{col_name}_range_check",
                "column_name": col_name,
                "severity": "warning",
                "confidence_score": 0.62,
                "rule_description": f"{col_name} should be reviewed for numeric anomalies",
                "logic_sql": f"SELECT * FROM {table_fqn} WHERE {col_name} IS NULL",
                "rule_type": "range",
                "approval_status": "review",
                "session_context": table_fqn,
            })

    return suggestions


def _preview_value(value):
    if value is None:
        return None

    if isinstance(value, dict):
        try:
            return json.dumps(value, default=str)
        except Exception:
            return str(value)

    if isinstance(value, (list, tuple, set)):
        try:
            return json.dumps(list(value), default=str)
        except Exception:
            return str(value)

    if hasattr(value, "tolist") and not isinstance(value, (str, bytes)):
        try:
            return json.dumps(value.tolist(), default=str)
        except Exception:
            return str(value)

    try:
        na_result = pd.isna(value)
        if isinstance(na_result, (bool, type(True))) and na_result:
            return None
    except Exception:
        pass

    return str(value)


def _sample_rows_preview(df: pd.DataFrame, limit: int = 10) -> list[dict]:
    if df is None or df.empty:
        return []
    rows = []
    for _, row in df.head(limit).iterrows():
        rows.append({k: _preview_value(v) for k, v in row.to_dict().items()})
    return rows


def _build_profile_panel(profile_payload: dict):
    profile = coerce_table_profile(profile_payload)
    columns_data = []
    for col in profile.columns:
        columns_data.append({
            "name": col.name,
            "data_type": col.data_type,
            "nullable": "Yes" if col.nullable else "No",
            "likely_key": "Yes" if col.likely_key else "No",
            "freshness_candidate": "Yes" if col.likely_freshness_column else "No",
            "semantics": ", ".join(col.inferred_semantics or []),
        })

    sample_rows = profile_payload.get("sample_rows") or []

    cols_tbl = dash_table.DataTable(
        data=columns_data,
        columns=[
            {"name": "Column", "id": "name"},
            {"name": "Data type", "id": "data_type"},
            {"name": "Nullable", "id": "nullable"},
            {"name": "Likely key", "id": "likely_key"},
            {"name": "Freshness candidate", "id": "freshness_candidate"},
            {"name": "Inferred semantics", "id": "semantics"},
        ],
        page_size=12,
        style_table={"overflowX": "auto"},
        style_cell={
            "fontSize": "12px",
            "padding": "8px 10px",
            "whiteSpace": "normal",
            "height": "auto",
            "maxWidth": "280px",
        },
        style_header={
            "backgroundColor": "#EEF2FF",
            "color": "#4338CA",
            "fontWeight": "700",
        },
    )

    sample_tbl = (
        dash_table.DataTable(
            data=sample_rows,
            columns=[{"name": c, "id": c} for c in (list(sample_rows[0].keys()) if sample_rows else [])],
            page_size=5,
            style_table={"overflowX": "auto"},
            style_cell={
                "fontSize": "12px",
                "padding": "8px 10px",
                "whiteSpace": "normal",
                "height": "auto",
                "maxWidth": "260px",
            },
            style_header={
                "backgroundColor": "#EEF2FF",
                "color": "#4338CA",
                "fontWeight": "700",
            },
        )
        if sample_rows else html.Div("No sample rows available.", className="card-copy")
    )

    return html.Div([
        dbc.Row([
            dbc.Col(html.Div([
                html.Div("Table profile", className="card-title-sm"),
                html.Div(profile.table_fqn, className="card-copy"),
                html.Div(f"Columns: {len(profile.columns)}", className="card-copy"),
                html.Div(f"Row count: {profile.row_count if profile.row_count is not None else 'Unavailable'}", className="card-copy"),
                html.Div(
                    f"Delta version: {profile.delta_version if profile.delta_version is not None else 'Unavailable'}",
                    className="card-copy"
                ),
                html.Div("Notes", className="card-title-sm mt-3"),
                html.Ul([html.Li(x) for x in (profile.notes or ["No profile notes available."])]),
            ], className="surface-card h-100"), md=4),

            dbc.Col(html.Div([
                html.Div("Inspect columns of the selected table", className="card-title-sm"),
                html.Div("Review inferred keys, freshness candidates, and column semantics before generating rules.", className="card-copy mb-2"),
                cols_tbl,
            ], className="surface-card h-100"), md=8),
        ], className="g-3"),

        html.Div([
            html.Div("Sample rows", className="card-title-sm"),
            html.Div("Preview of the selected table to support design review and AI rule generation.", className="card-copy mb-2"),
            sample_tbl,
        ], className="surface-card mt-3"),
    ], className="fade-in")


def _build_existing_rules_panel(table_fqn: str, token: str, warehouse_id: str):
    mappings_df = map_list(token or DB_TOKEN_ENV or "", table_filter=table_fqn, warehouse_id=warehouse_id or "")
    suggestions_df = suggestions_list(token or DB_TOKEN_ENV or "", warehouse_id=warehouse_id or "")
    if not suggestions_df.empty and "session_context" in suggestions_df.columns:
        suggestions_df = suggestions_df[suggestions_df["session_context"].astype(str) == table_fqn]

    related_rule_ids = set()
    if not mappings_df.empty and "rule_id" in mappings_df.columns:
        related_rule_ids.update(mappings_df["rule_id"].dropna().astype(str).tolist())

    rules_df = br_list_with_stats(token or DB_TOKEN_ENV or "", warehouse_id=warehouse_id or "")
    if related_rule_ids and not rules_df.empty and "rule_id" in rules_df.columns:
        rules_df = rules_df[rules_df["rule_id"].astype(str).isin(related_rule_ids)]
    else:
        rules_df = pd.DataFrame()

    return html.Div([
        html.Div("Existing coverage for this table", className="card-title-sm"),
        dbc.Row([
            dbc.Col(kpi_card("Mapped rules", int(len(mappings_df)) if not mappings_df.empty else 0, "🧩", "primary"), md=4),
            dbc.Col(kpi_card("Saved suggestions", int(len(suggestions_df)) if not suggestions_df.empty else 0, "📝", "warning"), md=4),
            dbc.Col(kpi_card("Reusable rules linked", int(len(rules_df)) if not rules_df.empty else 0, "📚", "success"), md=4),
        ], className="g-3 mb-3"),

        html.Div([
            html.Div("Mapped rules", className="card-title-sm"),
            (
                dash_table.DataTable(
                    data=mappings_df[["rule_name", "column_name", "effective_severity", "effective_status"]].fillna("").to_dict("records"),
                    columns=[
                        {"name": "Rule", "id": "rule_name"},
                        {"name": "Column", "id": "column_name"},
                        {"name": "Severity", "id": "effective_severity"},
                        {"name": "Status", "id": "effective_status"},
                    ],
                    page_size=8,
                    style_table={"overflowX": "auto"},
                    style_cell={"fontSize": "12px", "padding": "8px 10px", "whiteSpace": "normal", "height": "auto"},
                )
                if not mappings_df.empty else html.Div("No mapped rules found for this table yet.", className="card-copy")
            )
        ], className="surface-card"),

        html.Div([
            html.Div("Saved AI suggestions", className="card-title-sm"),
            (
                dash_table.DataTable(
                    data=suggestions_df[["rule_name", "column_name", "severity", "approval_status", "confidence_score"]].fillna("").to_dict("records"),
                    columns=[
                        {"name": "Rule", "id": "rule_name"},
                        {"name": "Column", "id": "column_name"},
                        {"name": "Severity", "id": "severity"},
                        {"name": "Approval status", "id": "approval_status"},
                        {"name": "Confidence", "id": "confidence_score"},
                    ],
                    page_size=8,
                    style_table={"overflowX": "auto"},
                    style_cell={"fontSize": "12px", "padding": "8px 10px", "whiteSpace": "normal", "height": "auto"},
                )
                if not suggestions_df.empty else html.Div("No saved AI suggestions found for this table yet.", className="card-copy")
            )
        ], className="surface-card mt-3"),
    ], className="fade-in")


def register_callbacks(app):

    @app.callback(
        Output("onboard-catalog", "options"),
        Output("onboard-catalog", "value"),
        Output("onboard-schema", "options"),
        Output("onboard-schema", "value"),
        Output("onboard-table", "options"),
        Output("onboard-table", "value"),
        Output("onboard-load-feedback", "children"),
        Input("onboard-load-btn", "n_clicks"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def load_catalogs(_, token, warehouse_id):
        resolved_token = token or DB_TOKEN_ENV or ""
        resolved_warehouse_id = warehouse_id or ""

        try:
            cats = uc_catalogs(resolved_token, warehouse_id=resolved_warehouse_id)
            options = [{"label": c, "value": c} for c in cats if str(c).strip()]
            if not options:
                return [], None, [], None, [], None, dbc.Alert(
                    "No catalogs were returned. Check Databricks host/token, warehouse access, or Unity Catalog permissions.",
                    color="warning",
                )

            return options, None, [], None, [], None, dbc.Alert(
                f"Loaded {len(options)} catalog(s).",
                color="success",
            )
        except Exception as exc:
            print("[onboard] load_catalogs failed:", exc)
            return [], None, [], None, [], None, dbc.Alert(
                f"Failed to load catalogs: {exc}",
                color="danger",
            )

    @app.callback(
        Output("onboard-schema", "options"),
        Output("onboard-schema", "value"),
        Output("onboard-table", "options"),
        Output("onboard-table", "value"),
        Input("onboard-catalog", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
    )
    def load_schemas(catalog, token, warehouse_id):
        if not catalog:
            return [], None, [], None
        try:
            schemas = uc_schemas(catalog, token or DB_TOKEN_ENV or "", warehouse_id=warehouse_id or "")
            return [{"label": s, "value": s} for s in schemas], None, [], None
        except Exception as exc:
            print("[onboard] load_schemas failed:", exc)
            return [], None, [], None

    @app.callback(
        Output("onboard-table", "options"),
        Output("onboard-table", "value"),
        Input("onboard-schema", "value"),
        State("onboard-catalog", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
    )
    def load_tables(schema, catalog, token, warehouse_id):
        if not (catalog and schema):
            return [], None
        try:
            tables = uc_tables(catalog, schema, token or DB_TOKEN_ENV or "", warehouse_id=warehouse_id or "")
            return [{"label": t, "value": t} for t in tables], None
        except Exception as exc:
            print("[onboard] load_tables failed:", exc)
            return [], None

    @app.callback(
        Output("onboard-profile-store", "data"),
        Output("onboard-profile-panel", "children"),
        Output("onboard-existing-rules-panel", "children"),
        Output("onboard-load-feedback", "children"),
        Input("onboard-inspect-btn", "n_clicks"),
        State("onboard-catalog", "value"),
        State("onboard-schema", "value"),
        State("onboard-table", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def load_table_profile(_, catalog, schema, table, token, warehouse_id):
        if not (catalog and schema and table):
            return no_update, no_update, no_update, dbc.Alert(
                "Select catalog, schema, and table first.",
                color="warning"
            )

        fqn = f"{catalog}.{schema}.{table}"
        t = token or DB_TOKEN_ENV or ""
        try:
            details = uc_table_details(fqn, t)
            table_tags = uc_table_tags(fqn, t, warehouse_id or "")
            column_tags = uc_column_tags(fqn, t, warehouse_id or "")
            profile = build_profile_from_table_details(fqn, details, table_tags=table_tags, column_tags=column_tags).model_dump()

            sample_df = qry(
                f"SELECT * FROM {fqn} LIMIT 20",
                token or DB_TOKEN_ENV or "",
                warehouse_id or "",
            )
            sample_rows = _sample_rows_preview(sample_df, limit=10)

            profile["sample_rows"] = sample_rows
            profile["detail"] = details.get("detail", {}) or {}

            profile_panel = _build_profile_panel(profile)
            existing_rules_panel = _build_existing_rules_panel(
                fqn,
                token or DB_TOKEN_ENV or "",
                warehouse_id or "",
            )

            return (
                profile,
                profile_panel,
                existing_rules_panel,
                dbc.Alert(f"Loaded design profile for {fqn}.", color="success"),
            )
        except Exception as exc:
            print("[onboard] load_table_profile failed:", exc)
            return {}, html.Div(), html.Div(), dbc.Alert(str(exc), color="danger")

    @app.callback(
        Output("onboard-suggestions-store", "data"),
        Output("onboard-suggestions-panel", "children"),
        Output("onboard-test-panel", "children", allow_duplicate=True),
        Input("onboard-generate-btn", "n_clicks"),
        State("onboard-profile-store", "data"),
        State("onboard-context", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def generate_rules(_, profile, context, token, warehouse_id):
        if not profile:
            return no_update, dbc.Alert("Inspect a table first.", color="warning")

        table_fqn = str(profile.get("table_fqn", "")).strip()
        columns = profile.get("columns", []) or []
        sample_rows = profile.get("sample_rows", []) or []

        try:
            suggestions = _safe_ai_generate_rules(
                table_fqn=table_fqn,
                columns=columns,
                sample_rows=sample_rows,
                user_context=context or "",
                token=token,
                warehouse_id=warehouse_id,
            )

            if not suggestions:
                return [], dbc.Alert("No rules generated.", color="warning")

            for s in suggestions:
                s["session_context"] = s.get("session_context") or table_fqn
                s["approval_status"] = s.get("approval_status") or "review"
                s["rule_name"] = s.get("rule_name") or "generated_rule"
                s["severity"] = s.get("severity") or "warning"
                s["confidence_score"] = s.get("confidence_score", 0.5)
                s["column_name"] = s.get("column_name") or ""
                s["logic_sql"] = s.get("logic_sql") or ""

            table = dash_table.DataTable(
                id="onboard-suggestions-table",
                data=suggestions,
                columns=[
                    {"name": "Rule", "id": "rule_name"},
                    {"name": "Column", "id": "column_name"},
                    {"name": "Severity", "id": "severity"},
                    {"name": "Confidence", "id": "confidence_score"},
                    {"name": "SQL Logic", "id": "logic_sql"},
                ],
                style_table={"overflowX": "auto"},
                style_header={
                    "backgroundColor": "#EEF2FF",
                    "color": "#4338CA",
                    "fontWeight": "700",
                    "border": "1px solid #E2E8F0",
                },
                style_cell={
                    "backgroundColor": "#FFFFFF",
                    "color": "#334155",
                    "border": "1px solid #F1F5F9",
                    "fontSize": "12px",
                    "padding": "10px 12px",
                    "whiteSpace": "normal",
                    "height": "auto",
                },
                page_size=10,
            )

            table = html.Div([
                html.Div("Rule suggestions", className="card-title-sm"),
                table
            ])

            # Also clear the test panel when new rules are generated
            return suggestions, html.Div(table, className="surface-card fade-in"), None

        except Exception as exc:
            print("[onboard] generate_rules failed:", exc)
            return [], dbc.Alert(str(exc), color="danger")

    @app.callback(
        Output("onboard-save-feedback", "children"),
        Input("onboard-save-btn", "n_clicks"),
        State("onboard-suggestions-store", "data"),
        State("session-token", "data"),
        prevent_initial_call=True,
    )
    def save_suggestions(_, suggestions, token):
        if not suggestions:
            return dbc.Alert("No suggestions to save.", color="warning")

        saved = 0
        for s in suggestions:
            try:
                ai_save_suggestion(s, token or DB_TOKEN_ENV or "")
                saved += 1
            except Exception as exc:
                print("[onboard] save suggestion failed:", exc)

        return dbc.Alert(f"Saved {saved} suggestion(s).", color="success")

    @app.callback(
        Output("onboard-test-panel", "children", allow_duplicate=True),
        Input("onboard-test-btn", "n_clicks"),
        State("onboard-suggestions-table", "selected_rows"),
        State("onboard-suggestions-store", "data"),
        State("onboard-profile-store", "data"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def test_selected_rules(n_clicks, selected_rows, suggestions, profile, token, wh_id):
        if not suggestions or not selected_rows:
            return dbc.Alert("Select one or more rules from the suggestions table to test.", color="warning")

        if not profile:
            return dbc.Alert("No table profile available to test against.", color="danger")

        table_fqn = profile.get("table_fqn")
        selected_suggestions = [suggestions[i] for i in selected_rows]

        results = []
        for s in selected_suggestions:
            sql = s.get("logic_sql")
            if not sql:
                results.append({
                    "Rule": s.get("rule_name"),
                    "Result": "⚠️ Skip",
                    "Message": "No SQL logic provided for this rule."
                })
                continue

            try:
                # Run a dry-run check (LIMIT 5) to see if the SQL is valid and if it returns any failures
                test_sql = f"SELECT * FROM ({sql}) LIMIT 5"
                df = qry(test_sql, token or DB_TOKEN_ENV or "", wh_id or "")

                if df is None:
                    results.append({"Rule": s.get("rule_name"), "Result": "❌ Error", "Message": "Query returned no result."})
                elif df.empty:
                    results.append({"Rule": s.get("rule_name"), "Result": "✅ Pass", "Message": "No violations found in sample."})
                else:
                    results.append({"Rule": s.get("rule_name"), "Result": "⚠️ Fail", "Message": f"Found {len(df)} sample violations."})
            except Exception as e:
                results.append({"Rule": s.get("rule_name"), "Result": "❌ Error", "Message": str(e)})

        test_table = dash_table.DataTable(
            data=results,
            columns=[{"name": i, "id": i} for i in ["Rule", "Result", "Message"]],
            style_cell={"fontSize": "12px", "padding": "8px", "whiteSpace": "normal", "height": "auto"},
            style_header={"backgroundColor": "#F8FAFC", "fontWeight": "700"},
            style_data_conditional=[
                {"if": {"filter_query": "{Result} = \"✅ Pass\""}, "color": C["success"]},
                {"if": {"filter_query": "{Result} = \"⚠️ Fail\""}, "color": C["warning"]},
                {"if": {"filter_query": "{Result} = \"❌ Error\""}, "color": C["danger"]},
            ]
        )

        return html.Div([
            html.Div("Rule test results (Sample run)", className="card-title-sm"),
            html.Div("Testing selected rules against a sample of the source table...", className="card-copy mb-2"),
            test_table
        ], className="surface-card fade-in border-info")