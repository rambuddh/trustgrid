from dash import html, dcc
import dash_bootstrap_components as dbc

from trustgrid.tg_components import page_header
from trustgrid.tg_config import RUN_MODE_OPTIONS
from trustgrid.pages.shared import advanced_placeholder, suggestions_review_table

def run_rules_page():
    return html.Div([
        page_header('Run Rules', 'Execute quality checks against selected tables, rules, or mappings using the active QA engineer workflows.', eyebrow='Manual execution'),

        # Hidden stores
        dcc.Store(id='run-rules-all-rule-opts', data=[]),
        dcc.Store(id='run-rules-all-mapping-opts', data=[]),
        dcc.Store(id='run-rules-current-run-id'),
        dcc.Store(id='run-rules-run-state', data={}),
        # Interval — DISABLED by default
        dcc.Interval(id='run-rules-progress-interval', interval=120000, n_intervals=0, disabled=True),
        # Toast area
        html.Div(id='run-rules-toast-area'),

        # ── Scope card ──
        html.Div([
            html.Div('Execution scope', className='card-title-sm mb-2'),
            dbc.Row([
                dbc.Col([
                    dbc.Label('Run mode'),
                    dcc.Dropdown(id='run-rules-run-mode', options=RUN_MODE_OPTIONS, value='table', clearable=False),
                ], md=3),
                dbc.Col([
                    dbc.Label('Compute mode'),
                    dcc.Dropdown(
                        id='run-rules-compute-mode',
                        options=[
                            {'label': 'SQL Warehouse', 'value': 'sql_warehouse'},
                            {'label': 'Workflow Job', 'value': 'workflow_job'},
                            {'label': 'PySpark Cluster', 'value': 'pyspark_cluster'},
                        ],
                        value='sql_warehouse', clearable=False,
                    ),
                ], md=3),
                dbc.Col([
                    dbc.Label('Select table(s)'),
                    dcc.Dropdown(id='run-rules-table-dropdown', multi=True, placeholder='Select table(s)', optionHeight=44),
                    html.Div(id='run-rules-selected-table-hint', className='card-copy mt-2'),
                ], md=6),
            ], className='g-3'),

            # Rule and mapping — scrollable containers
            dbc.Row([
                dbc.Col([
                    dbc.Label('Resolved rules'),
                    html.Div(
                        dcc.Dropdown(id='run-rules-rule-dropdown', multi=True, placeholder='Auto-populated', optionHeight=40),
                        style={'maxHeight': '130px', 'overflowY': 'auto', 'border': '1px solid rgba(226,232,240,0.5)', 'borderRadius': '12px', 'padding': '3px'},
                    ),
                ], md=6),
                dbc.Col([
                    dbc.Label('Resolved mappings'),
                    html.Div(
                        dcc.Dropdown(id='run-rules-mapping-dropdown', multi=True, placeholder='Auto-populated', optionHeight=40),
                        style={'maxHeight': '130px', 'overflowY': 'auto', 'border': '1px solid rgba(226,232,240,0.5)', 'borderRadius': '12px', 'padding': '3px'},
                    ),
                ], md=6),
            ], className='g-3 mt-1'),

            html.Div(id='run-rules-scope-summary', className='mt-2'),

            # ── Compute config — Job ID is a STATIC top-level field ──
            html.Div(id='run-rules-compute-extra', className='mt-2'),
            dbc.Collapse([
                dbc.Row([
                    dbc.Col([
                        dbc.Label('Databricks Job ID'),
                        dbc.Input(id='run-rules-job-id', placeholder='e.g. 123456789', type='text'),
                    ], md=4),
                    dbc.Col([
                        dbc.Label('Parameters (auto-generated)'),
                        dbc.Textarea(id='run-rules-job-params', style={'minHeight': '80px', 'fontFamily': 'ui-monospace, monospace', 'fontSize': '11px'}, placeholder='Auto-filled from scope...'),
                    ], md=8),
                ], className='g-3'),
            ], id='run-rules-notebook-config-collapse', is_open=False, className='surface-subtle mt-2', style={'padding': '12px', 'borderRadius': '12px'}),

            dbc.Collapse([
                dbc.Row([
                    dbc.Col([dbc.Label('Cluster ID'), dbc.Input(id='run-rules-cluster-id', placeholder='Enter cluster id')], md=6),
                ], className='g-3'),
            ], id='run-rules-cluster-config-collapse', is_open=False, className='surface-subtle mt-2', style={'padding': '12px', 'borderRadius': '12px'}),
        ], className='surface-card'),

        # trustgrid/pages/run_rules.py:85-92
        html.Div([
            dbc.Button('Preview', id='run-rules-preview-btn', color='light', size='sm', className='me-2'),
            dbc.Button('Run now', id='run-rules-run-btn', color='primary', size='sm', className='me-2'),
            dbc.Button('Refresh history', id='run-history-refresh-btn', color='secondary', size='sm'),
            dbc.Button('Remove selected runs', id='run-history-remove-btn', color='danger', outline=True, size='sm'),
            dbc.Button('Check status now', id='run-status-check-btn', color='info', outline=True, size='sm'),
            html.Div(id='run-rules-feedback', className='inline-feedback ms-3', style={'flex': '1'}),
        ], className='d-flex align-items-center flex-wrap gap-2 mt-3 mb-3',
           style={'position': 'sticky', 'bottom': '0', 'background': 'linear-gradient(0deg, rgba(244,247,251,1) 70%, rgba(244,247,251,0) 100%)', 'padding': '12px 0 6px', 'zIndex': '100'}),
        html.Div(id='run-rules-preview-panel'),
        html.Div(id='run-progress-panel', className='mt-3'),
        html.Div(id='run-kpis', className='mt-3'),
        html.Div(id='run-history-panel', className='mt-3'),

        # Hidden fields only needed for notebook_path backward compat
        dcc.Input(id='run-rules-notebook-path', type='hidden', value=''),
    ], className='page-fade')