"""
trustgrid/pages/rca.py
Root Cause Analysis — back-trace failures through upstream lineage.
"""
from __future__ import annotations

from dash import dcc, html
import dash_bootstrap_components as dbc

from trustgrid.tg_components import page_header, empty_state
from trustgrid.tg_config import C


def layout():
    return html.Div(className="page-fade", children=[
        page_header(
            eyebrow="Data Quality",
            title="Root Cause Analysis",
            subtitle="Back-trace a failing table through upstream lineage to find where the problem originates.",
        ),

        dcc.Store(id="rca-result-store"),

        # ── Table selector ────────────────────────────────────────────────────
        html.Div(className="surface-card mb-3", children=[
            html.Div("Select a failing table to investigate", className="card-title-sm mb-2"),
            dbc.Row(className="g-3 align-items-end", children=[
                dbc.Col(md=4, children=[
                    dbc.Label("Catalog"),
                    dcc.Dropdown(id="rca-catalog", placeholder="Select catalog"),
                ]),
                dbc.Col(md=4, children=[
                    dbc.Label("Schema"),
                    dcc.Dropdown(id="rca-schema", placeholder="Select schema"),
                ]),
                dbc.Col(md=3, children=[
                    dbc.Label("Table"),
                    dcc.Dropdown(id="rca-table", placeholder="Select table"),
                ]),
                dbc.Col(md=1, className="d-flex align-items-end", children=[
                    dbc.Button("Load", id="rca-load-btn", color="secondary",
                               size="sm", className="w-100"),
                ]),
            ]),
            html.Div(className="mt-3", children=[
                dbc.Row(className="g-3 align-items-end", children=[
                    dbc.Col(md=3, children=[
                        dbc.Label("Or enter FQN directly"),
                        dbc.Input(id="rca-fqn-input",
                                  placeholder="catalog.schema.table"),
                    ]),
                    dbc.Col(md=2, children=[
                        dbc.Label("Lookback days"),
                        dbc.Input(id="rca-lookback-days", type="number",
                                  value=7, min=1, max=90),
                    ]),
                    dbc.Col(md=2, children=[
                        dbc.Label("Max depth"),
                        dbc.Input(id="rca-max-depth", type="number",
                                  value=4, min=1, max=8),
                    ]),
                    dbc.Col(md=2, className="d-flex align-items-end", children=[
                        dbc.Button("Trace RCA", id="rca-trace-btn",
                                   color="primary", size="sm", className="w-100"),
                    ]),
                ]),
            ]),
            html.Div(id="rca-trace-feedback", className="mt-2"),
        ]),

        # ── Diagnosis banner ─────────────────────────────────────────────────
        html.Div(id="rca-diagnosis-banner", className="mb-3"),

        # ── RCA chain ────────────────────────────────────────────────────────
        dcc.Loading(type="circle", color=C["primary"], children=[
            html.Div(id="rca-chain-panel", children=[
                empty_state(
                    title="No RCA results yet",
                    description="Select a table and click 'Trace RCA' to back-trace upstream failures.",
                ),
            ]),
        ]),

        # ── Persistent failures panel ─────────────────────────────────────────
        html.Div(className="surface-card mt-3", children=[
            html.Div("Persistent failures (failing 3+ days)", className="card-title-sm mb-2"),
            html.Div(
                "These rule+table combinations have been failing consistently. "
                "Consider acknowledging them as known issues if the fix is in-progress.",
                className="card-copy mb-3",
            ),
            dbc.Button("Scan for Persistent Failures", id="rca-persistent-scan-btn",
                       color="secondary", size="sm"),
            dcc.Loading(type="circle", color=C["primary"], children=[
                html.Div(id="rca-persistent-panel", className="mt-3"),
            ]),
        ]),
    ])
