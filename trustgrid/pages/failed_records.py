"""
trustgrid/pages/failed_records.py
Failed Records — deep-dive page for investigating rule violations.

Shows every captured failed row with:
  - Filters: table, rule, severity, date range
  - Inline JSON viewer for the failed row
  - AI root-cause explanation on demand
  - Export to CSV
  - Trend sparkline per rule
"""
from __future__ import annotations

from dash import dcc, html, dash_table
import dash_bootstrap_components as dbc

from trustgrid.tg_components import page_header, empty_state
from trustgrid.tg_config import C


def layout():
    return html.Div(className="page-fade", children=[
        page_header(
            eyebrow="Data Quality",
            title="Failed Records",
            subtitle="Investigate rows that violated active rules — drill down by table, rule, or severity.",
            actions=html.Div(className="page-actions", children=[
                dbc.Button("Export CSV", id="fr-export-btn", color="light", size="sm",
                           className="btn btn-secondary"),
                dbc.Button("Refresh", id="fr-refresh-btn", color="primary", size="sm",
                           className="btn btn-primary"),
            ]),
        ),

        # ── Download anchor (hidden) ──────────────────────────────────────────
        dcc.Download(id="fr-download"),

        # ── Filter bar ───────────────────────────────────────────────────────
        html.Div(className="surface-card mb-3", children=[
            dbc.Row(className="g-3", children=[
                dbc.Col(md=3, children=[
                    html.Label("Table", className="stacked-label"),
                    dcc.Dropdown(id="fr-filter-table", placeholder="All tables",
                                 clearable=True, style={"fontSize": "13px"}),
                ]),
                dbc.Col(md=3, children=[
                    html.Label("Rule", className="stacked-label"),
                    dcc.Dropdown(id="fr-filter-rule", placeholder="All rules",
                                 clearable=True, style={"fontSize": "13px"}),
                ]),
                dbc.Col(md=2, children=[
                    html.Label("Severity", className="stacked-label"),
                    dcc.Dropdown(
                        id="fr-filter-severity",
                        options=[
                            {"label": "Critical", "value": "critical"},
                            {"label": "Warning",  "value": "warning"},
                            {"label": "Info",     "value": "info"},
                        ],
                        placeholder="All", clearable=True,
                        style={"fontSize": "13px"},
                    ),
                ]),
                dbc.Col(md=3, children=[
                    html.Label("Date range", className="stacked-label"),
                    dcc.DatePickerRange(
                        id="fr-filter-date",
                        display_format="YYYY-MM-DD",
                        style={"fontSize": "13px"},
                    ),
                ]),
                dbc.Col(md=1, className="d-flex align-items-end", children=[
                    dbc.Button("Apply", id="fr-apply-btn", color="primary",
                               size="sm", className="btn btn-primary w-100"),
                ]),
            ]),
        ]),

        # ── KPI strip ────────────────────────────────────────────────────────
        dbc.Row(className="g-3 mb-3", id="fr-kpi-row"),

        # ── Main table ───────────────────────────────────────────────────────
        html.Div(className="surface-card", children=[
            html.Div(className="d-flex justify-content-between align-items-center mb-3", children=[
                html.Div(id="fr-record-count",
                         className="card-title-sm",
                         children="Loading failed records…"),
                dbc.Button("AI Explain Selected", id="fr-ai-explain-btn",
                           color="light", size="sm", className="btn btn-secondary",
                           disabled=True),
            ]),
            dcc.Loading(type="circle", color=C["primary"], children=[
                html.Div(id="fr-table-container", children=[
                    empty_state(
                        title="No failed records",
                        description="Run some rules to capture failures, then come back here.",
                    )
                ]),
            ]),
        ]),

        # ── Action bar: Acknowledge + JIRA ───────────────────────────────────
        html.Div(className="surface-card mb-3", id="fr-action-bar",
                 style={"display": "none"}, children=[
            dbc.Row(className="g-2 align-items-center", children=[
                dbc.Col(width="auto", children=[
                    dbc.Badge("Known Issue", color="warning", pill=True,
                              id="fr-known-issue-badge", className="me-2",
                              style={"display": "none"}),
                ]),
                dbc.Col(width="auto", children=[
                    dbc.Button("Acknowledge as Known Issue", id="fr-acknowledge-btn",
                               color="warning", size="sm", outline=True),
                ]),
                dbc.Col(width="auto", children=[
                    dbc.Button("Create JIRA Ticket", id="fr-jira-btn",
                               color="secondary", size="sm", outline=True),
                ]),
                dbc.Col(width="auto", children=[
                    dbc.Button("View Existing JIRA", id="fr-jira-search-btn",
                               color="secondary", size="sm", outline=True),
                ]),
                dbc.Col(children=[
                    html.Div(id="fr-action-feedback", className="inline-feedback"),
                ]),
            ]),
        ]),

        # ── Acknowledge modal ─────────────────────────────────────────────────
        dbc.Modal(
            id="fr-acknowledge-modal",
            size="md",
            is_open=False,
            children=[
                dbc.ModalHeader(dbc.ModalTitle("Acknowledge Known Issue")),
                dbc.ModalBody([
                    html.P("Mark this failure as a known issue. Alerts will be "
                           "suppressed until the expiry date (or indefinitely if left blank).",
                           className="card-copy"),
                    dbc.Label("Notes (describe the known cause or ticket reference)"),
                    dbc.Textarea(id="fr-ack-notes", rows=3,
                                 placeholder="e.g. 'ETL bug DQ-123 — fix scheduled for next sprint'"),
                    dbc.Label("Expires on (optional — leave blank for indefinite)", className="mt-2"),
                    dbc.Input(id="fr-ack-expires", type="date"),
                    dbc.Label("JIRA key (optional)", className="mt-2"),
                    dbc.Input(id="fr-ack-jira-key", placeholder="e.g. DQ-456"),
                    dbc.Label("Confluence page ID (optional)", className="mt-2"),
                    dbc.Input(id="fr-ack-confluence-id", placeholder="e.g. 123456789"),
                ]),
                dbc.ModalFooter([
                    dbc.Button("Save Acknowledgment", id="fr-ack-save-btn",
                               color="warning", className="me-2"),
                    dbc.Button("Cancel", id="fr-ack-cancel-btn",
                               color="secondary"),
                ]),
            ],
        ),

        # ── JIRA search modal ─────────────────────────────────────────────────
        dbc.Modal(
            id="fr-jira-search-modal",
            size="lg",
            is_open=False,
            children=[
                dbc.ModalHeader(dbc.ModalTitle("Related JIRA Tickets")),
                dbc.ModalBody([
                    html.Div(id="fr-jira-search-results"),
                ]),
                dbc.ModalFooter(
                    dbc.Button("Close", id="fr-jira-search-close",
                               color="secondary", className="ms-auto")
                ),
            ],
        ),

        # ── Row detail drawer (slide-in panel) ───────────────────────────────
        dbc.Offcanvas(
            id="fr-detail-drawer",
            title="Failed Row Detail",
            placement="end",
            style={"width": "520px"},
            children=[
                html.Div(id="fr-detail-body"),
            ],
        ),

        # ── AI explanation modal ──────────────────────────────────────────────
        dbc.Modal(
            id="fr-ai-modal",
            size="lg",
            is_open=False,
            children=[
                dbc.ModalHeader(dbc.ModalTitle("AI Root-Cause Analysis")),
                dbc.ModalBody([
                    dcc.Loading(type="circle", color=C["primary"],
                                children=html.Div(id="fr-ai-output")),
                ]),
                dbc.ModalFooter(
                    dbc.Button("Close", id="fr-ai-modal-close",
                               color="secondary", className="ms-auto")
                ),
            ],
        ),

        # ── Stores ───────────────────────────────────────────────────────────
        dcc.Store(id="fr-store-records"),
        dcc.Store(id="fr-store-selected-row"),
    ])
