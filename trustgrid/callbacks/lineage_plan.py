from __future__ import annotations

from dash import Input, Output, State, html, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_config import DB_TOKEN_ENV


_PRIORITY_COLOR = {'critical': 'danger', 'high': 'warning', 'medium': 'primary', 'low': 'secondary'}


def register_callbacks(app):
    # Populate the anchor dropdown from whatever tables the user has picked
    @app.callback(
        Output("ct-lineage-anchor", "options"),
        Input("ct-tables-selector", "value"),
        prevent_initial_call=False,
    )
    def sync_anchor_options(selected_tables):
        if not selected_tables:
            return []
        return [{"label": t, "value": t} for t in selected_tables]

    # Generate the lineage-driven plan
    @app.callback(
        Output("ct-lineage-plan-panel", "children"),
        Output("ct-lineage-plan-store", "data"),
        Output("ct-lineage-promote-btn", "disabled"),
        Input("ct-lineage-plan-btn", "n_clicks"),
        State("ct-lineage-anchor", "value"),
        State("ct-lineage-depth", "value"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def generate_plan(_n, anchor, depth, token, warehouse_id):
        if not anchor:
            return dbc.Alert("Pick an anchor table first.", color="warning"), {}, True
        t = (token or DB_TOKEN_ENV or "").strip()
        if not t:
            return dbc.Alert("No session token — configure one in Settings.", color="warning"), {}, True
        try:
            from trustgrid.services.lineage_plan_service import generate_lineage_qa_plan
            plan = generate_lineage_qa_plan(anchor, t, warehouse_id or "", max_depth=int(depth or 4))
        except Exception as exc:
            return dbc.Alert(f"Lineage plan failed: {exc}", color="danger"), {}, True

        checks = plan.get("recommended_checks") or []
        upstream = plan.get("upstream_tables") or []
        fk_count = len(plan.get("fk_candidates") or [])

        summary_row = html.Div([
            dbc.Badge(f"{len(upstream)} upstream", color="secondary", className="me-2"),
            dbc.Badge(f"{fk_count} FK candidates", color="primary", className="me-2"),
            dbc.Badge(f"{len(checks)} recommended checks", color="success", className="me-2"),
            html.Span(plan.get("summary", ""), className="text-muted",
                      style={"fontSize": "12px"}),
        ], className="mb-2")

        if not checks:
            return html.Div([summary_row,
                             dbc.Alert("No checks derived — try a deeper lineage walk or a different anchor.",
                                       color="light")]), plan, True

        # Group by kind for readability
        by_kind: dict[str, list[dict]] = {}
        for c in checks:
            by_kind.setdefault(str(c.get("kind", "other")), []).append(c)

        sections = []
        for kind, items in sorted(by_kind.items()):
            rows = []
            for item in items[:8]:
                prio = str(item.get("priority", "medium")).lower()
                rows.append(html.Li([
                    dbc.Badge(prio.upper(), color=_PRIORITY_COLOR.get(prio, "secondary"),
                              className="me-2"),
                    html.Code(str(item.get("table_fqn", ""))),
                    html.Span(f" · {item.get('rationale', '')}",
                              className="text-muted ms-1", style={"fontSize": "12px"}),
                ], className="card-copy mb-1"))
            sections.append(html.Div([
                html.Div(kind.replace("_", " ").title(), className="card-title-sm mb-1",
                         style={"fontSize": "13px"}),
                html.Ul(rows, className="pro-list"),
            ], className="mb-2"))

        panel = html.Div([summary_row, *sections])
        return panel, plan, False

    # One-click promote: persist plan checks as recommendations
    @app.callback(
        Output("ct-lineage-promote-feedback", "children"),
        Input("ct-lineage-promote-btn", "n_clicks"),
        State("ct-lineage-plan-store", "data"),
        State("session-token", "data"),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def promote_plan(_n, plan, token, warehouse_id):
        if not plan or not plan.get("recommended_checks"):
            return dbc.Alert("No plan to promote — run 'Generate lineage plan' first.",
                             color="warning")
        t = (token or DB_TOKEN_ENV or "").strip()
        if not t:
            return dbc.Alert("No session token.", color="warning")
        try:
            from trustgrid.domain.models import RecommendationModel
            from trustgrid.services.recommendation_service import create_recommendation
        except Exception as exc:
            return dbc.Alert(f"Promotion unavailable: {exc}", color="danger")

        anchor = plan.get("target_table", "")
        created = 0
        errors: list[str] = []
        for check in plan["recommended_checks"]:
            try:
                rec = RecommendationModel(
                    recommendation_type="lineage_plan_check",
                    entity_type="table",
                    entity_key=str(check.get("table_fqn") or anchor),
                    title=f"{check.get('kind', 'check')} · {check.get('table_fqn', anchor)}",
                    summary=str(check.get("rationale", "")),
                    priority=str(check.get("priority", "medium")),
                    confidence_score=0.7,
                    evidence={
                        "anchor_table": anchor,
                        "kind": check.get("kind"),
                        "parent_fqn": check.get("parent_fqn"),
                        "sources": check.get("sources"),
                    },
                    proposed_payload=dict(check),
                    source="lineage_plan_service",
                )
                create_recommendation(rec, token=t, warehouse_id=warehouse_id or "")
                created += 1
            except Exception as exc:
                errors.append(str(exc))

        if created and not errors:
            return dbc.Alert(f"Promoted {created} lineage-plan check(s) as recommendations.",
                             color="success")
        if created and errors:
            return dbc.Alert(f"Promoted {created}, {len(errors)} failed. First: {errors[0]}",
                             color="warning")
        return dbc.Alert(f"Promotion failed. {errors[0] if errors else 'Unknown error.'}",
                         color="danger")
