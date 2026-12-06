"""
trustgrid/callbacks/rca.py
Callbacks for the Root Cause Analysis page.
"""
from __future__ import annotations

from dash import Input, Output, State, html, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_config import C


def register_callbacks(app):

    # ── Load catalogs ─────────────────────────────────────────────────────────
    @app.callback(
        Output("rca-catalog", "options"),
        Input("rca-load-btn", "n_clicks"),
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
        Output("rca-schema", "options"),
        Input("rca-catalog", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def load_schemas(catalog, token, warehouse_id):
        if not catalog:
            return []
        from trustgrid.tg_db import uc_schemas
        try:
            schemas = uc_schemas(catalog, token or "", warehouse_id=warehouse_id or "")
            return [{"label": s, "value": s} for s in schemas]
        except Exception:
            return []

    @app.callback(
        Output("rca-table", "options"),
        Input("rca-schema", "value"),
        State("rca-catalog", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def load_tables(schema, catalog, token, warehouse_id):
        if not catalog or not schema:
            return []
        from trustgrid.tg_db import uc_tables
        try:
            tables = uc_tables(catalog, schema, token or "", warehouse_id=warehouse_id or "")
            return [{"label": t, "value": f"{catalog}.{schema}.{t}"} for t in tables]
        except Exception:
            return []

    # ── Trace RCA ─────────────────────────────────────────────────────────────
    @app.callback(
        Output("rca-chain-panel", "children"),
        Output("rca-diagnosis-banner", "children"),
        Output("rca-result-store", "data"),
        Output("rca-trace-feedback", "children"),
        Input("rca-trace-btn", "n_clicks"),
        State("rca-table", "value"),
        State("rca-fqn-input", "value"),
        State("rca-lookback-days", "value"),
        State("rca-max-depth", "value"),
        State("session-token", "data"),
        prevent_initial_call=True,
    )
    def trace_rca(_, table_val, fqn_input, lookback_days, max_depth, token):
        fqn = (fqn_input or table_val or "").strip()
        if not fqn:
            return no_update, no_update, no_update, \
                dbc.Alert("Enter or select a table.", color="warning")

        from trustgrid.services.rca_service import trace_rca as _trace
        try:
            result = _trace(
                fqn,
                token=token or "",
                lookback_days=int(lookback_days or 7),
                max_depth=int(max_depth or 4),
            )
        except Exception as exc:
            return no_update, no_update, no_update, \
                dbc.Alert(f"RCA failed: {exc}", color="danger")

        chain = result.get("rca_chain", [])
        diagnosis = result.get("diagnosis", "")
        suspected = result.get("suspected_origins", [])

        # Diagnosis banner
        if not chain:
            banner = dbc.Alert(
                "No lineage or run history found for this table.", color="info")
        elif suspected and suspected[0] != fqn:
            banner = dbc.Alert(
                [html.Strong("Upstream origin suspected: "),
                 html.Span(diagnosis)],
                color="warning",
            )
        elif any(c["failure_status"] == "failing" for c in chain):
            banner = dbc.Alert(
                [html.Strong("Diagnosis: "), html.Span(diagnosis)],
                color="danger",
            )
        else:
            banner = dbc.Alert(
                [html.Strong("All clear: "), html.Span(diagnosis)],
                color="success",
            )

        # Build chain cards
        cards = []
        for node in chain:
            depth = node["depth"]
            status = node["failure_status"]
            is_origin = node["is_suspected_origin"]

            color_map = {"failing": "danger", "passing": "success", "unknown": "secondary"}
            badge_color = color_map.get(status, "secondary")
            border_color = C["danger"] if status == "failing" else (
                C["success"] if status == "passing" else C["border"])

            failed_rules_text = (
                ", ".join(node["failed_rules"][:5]) if node["failed_rules"]
                else "No recent failures"
            )

            origin_badge = dbc.Badge(
                "Suspected Origin", color="warning", pill=True, className="ms-2"
            ) if is_origin else None

            card = dbc.Card(
                dbc.CardBody([
                    html.Div(className="d-flex align-items-center mb-1", children=[
                        html.Span(
                            f"{'→ ' * depth}Depth {depth}",
                            style={"color": C["text2"], "fontSize": "11px",
                                   "marginRight": "8px"},
                        ),
                        dbc.Badge(status.title(), color=badge_color, pill=True),
                        origin_badge,
                    ]),
                    html.Div(node["table_fqn"],
                             style={"fontWeight": "700", "fontSize": "14px",
                                    "color": C["text0"]}),
                    html.Div(
                        f"Failed rules: {failed_rules_text}",
                        className="card-copy mt-1",
                        style={"fontSize": "12px"},
                    ),
                    html.Div(
                        "Last checked: {}  |  Pass rate: {}".format(
                            node.get('last_run_date') or 'N/A',
                            "{:.0%}".format(node['pass_rate']) if node.get('pass_rate') is not None else 'N/A',
                        ),
                        className="card-copy",
                        style={"fontSize": "11px", "color": C["text2"]},
                    ),
                ]),
                style={
                    "marginLeft": f"{depth * 24}px",
                    "marginBottom": "8px",
                    "border": f"1px solid {border_color}",
                    "borderRadius": "10px",
                },
            )
            cards.append(card)

        panel = html.Div([
            html.Div(
                f"Traced {len(chain)} node(s) across {result.get('upstream_table_count', 0)} "
                "upstream table(s).",
                className="card-copy mb-3",
            ),
            *cards,
        ])

        return panel, banner, result, ""

    # ── Persistent failures scan ──────────────────────────────────────────────
    @app.callback(
        Output("rca-persistent-panel", "children"),
        Input("rca-persistent-scan-btn", "n_clicks"),
        State("session-token", "data"),
        prevent_initial_call=True,
    )
    def scan_persistent(_, token):
        from trustgrid.services.known_issue_service import detect_persistent_failures
        try:
            df = detect_persistent_failures(token or "")
        except Exception as exc:
            return dbc.Alert(f"Scan failed: {exc}", color="danger")

        if df is None or df.empty:
            return dbc.Alert(
                "No persistent failures detected in the lookback window.",
                color="success",
            )

        rows = df.to_dict(orient="records")
        cards = []
        for r in rows:
            cards.append(
                dbc.Card(
                    dbc.CardBody([
                        html.Div(
                            className="d-flex justify-content-between align-items-center",
                            children=[
                                html.Div([
                                    html.Div(str(r.get("rule_name", "")),
                                             style={"fontWeight": "700",
                                                    "fontSize": "14px"}),
                                    html.Div(str(r.get("table_fqn", "")),
                                             className="card-copy"),
                                ]),
                                dbc.Badge(
                                    f"{r.get('consecutive_failing_days', 0)} days",
                                    color="danger", pill=True,
                                ),
                            ],
                        ),
                        html.Div(
                            f"First seen: {r.get('first_fail_date', 'N/A')}  |  "
                            f"Last seen: {r.get('last_fail_date', 'N/A')}",
                            className="card-copy mt-1",
                            style={"fontSize": "11px", "color": C["text2"]},
                        ),
                    ]),
                    className="mb-2",
                    style={"border": f"1px solid {C['danger']}", "borderRadius": "10px"},
                )
            )

        return html.Div(cards)
