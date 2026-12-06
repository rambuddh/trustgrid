from trustgrid.pages.shared import *
from trustgrid.pages.control_tower import control_tower_page
from dash import html, dcc
import dash_bootstrap_components as dbc


def home_page():
    return control_tower_page()

def get_started_page():
    def step(title, desc, href):
        return dcc.Link(
            html.Div([
                html.Div(title, className='quick-action-title'),
                html.Div(desc, className='quick-action-copy'),
            ], className='quick-action-card'),
            href=href
        )

    return html.Div([
        html.H2("Get Started with TrustGrid", className="page-title"),
        html.P(
            "Build, run, and monitor data quality using an AI-native workflow.",
            className="page-subtitle"
        ),

        html.Div([
            html.Div("How it works", className="card-title-sm"),
            html.Div(
                "Explore → Define rules → Run checks → Investigate → Monitor → Automate",
                className="card-copy"
            ),
        ], className="surface-card mb-4"),

        html.Div([
            html.Div("Start here", className="card-title-sm"),
            html.Div([
                step("1. Explore datasets",
                     "Browse tables and understand your data",
                     "/explorer"),
                step("2. Create rules",
                     "Define reusable data quality checks",
                     "/rule-studio"),
                step("3. Run validations",
                     "Execute rules on selected tables",
                     "/run-rules"),
                step("4. Investigate issues",
                     "Analyze failures and anomalies",
                     "/investigate"),
                step("5. Monitor quality",
                     "Track health and incidents",
                     "/monitor"),
            ], className="quick-action-grid"),
        ], className="surface-card mb-4"),

        # html.Div([
        #     html.Div("Automation & AI", className="card-title-sm"),
        #     html.Div([
        #         step("Automation Center",
        #              "Enable alerts, AI recommendations, and actions",
        #              "/automation-center"),
        #     ], className="quick-action-grid"),
        # ], className="surface-card mb-4"),

        html.Div([
            html.Div("Setup", className="card-title-sm"),
            html.Div([
                step("Configure Databricks",
                     "Set token, warehouse, and AI access",
                     "/settings"),
            ], className="quick-action-grid"),
        ], className="surface-card"),
    ], className="page-fade")