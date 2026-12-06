"""
trustgrid/pages/rules.py
Rules catalog — base rules tab + cross-table rules tab in one unified page.
"""
try:
    from .shared import *
except ImportError:
    from shared import *

from trustgrid.tg_config import C


def base_rules_catalog_tab():
    """Filter bar and action buttons for the Base Rules sub-tab.
    The KPI and table panels live in base_rules_page() directly so they exist
    in the DOM the moment the Rules catalog tab renders, before the inner tab
    switcher fires."""
    return html.Div([
        dbc.Row([
            dbc.Col(dbc.Input(id='base-rules-search', placeholder='Search rule name, description, or tags'), md=4),
            dbc.Col(dcc.Dropdown(id='base-rules-category', placeholder='Category'), md=3),
            dbc.Col(dcc.Dropdown(id='base-rules-severity', options=[{'label': x.title(), 'value': x} for x in ['critical', 'warning', 'info']], placeholder='Severity'), md=3),
            dbc.Col(dbc.Button('Refresh', id='base-rules-refresh-btn', color='secondary'), md=2),
        ], className='g-3'),
        dbc.Row([
            dbc.Col(dbc.Button('Activate selected', id='base-rules-activate-btn', color='success', size='sm', className='me-2'), width='auto'),
            dbc.Col(dbc.Button('Map selected', id='base-rules-map-btn', color='primary', size='sm', className='me-2'), width='auto'),
            dbc.Col(dbc.Button('Deactivate selected', id='base-rules-deactivate-btn', color='warning', size='sm', className='me-2'), width='auto'),
            dbc.Col(dbc.Button('Delete selected', id='base-rules-delete-btn', color='danger', size='sm'), width='auto'),
            dbc.Col(html.Div(id='base-rules-action-feedback', className='inline-feedback'), width=True),
        ], className='g-2 align-items-center mt-3'),
    ], className='surface-card mb-3')


def cross_table_rules_tab():
    """Inline cross-table rules UI — same content as the former standalone page."""
    return html.Div([
        dcc.Store(id="ct-generated-rules-store"),
        dcc.Store(id="ct-fk-graph-store"),
        dcc.Store(id="ct-selection-plan-store"),
        dcc.Store(id="ct-fk-suggestions-store"),

        # ── Table selector ────────────────────────────────────────────────────
        html.Div(className="surface-card mb-3", children=[
            html.Div("1. Select tables to analyse together", className="card-title-sm mb-2"),
            html.Div(
                "Choose 2–5 related tables. TrustGrid will discover FK relationships, "
                "build profiles, and AI-generate cross-table QA rules automatically.",
                className="card-copy mb-3",
            ),
            dbc.Row(className="g-3", children=[
                dbc.Col(md=3, children=[
                    dbc.Label("Catalog"),
                    dcc.Dropdown(id="ct-catalog", placeholder="Select catalog"),
                ]),
                dbc.Col(md=3, children=[
                    dbc.Label("Schema"),
                    dcc.Dropdown(id="ct-schema", placeholder="Select schema", multi=True),
                ]),
                dbc.Col(md=1, className="d-flex align-items-end", children=[
                    dbc.Button("Load", id="ct-load-btn", color="secondary", size="sm", className="w-100"),
                ]),
            ]),
            html.Div(id="ct-selection-summary", className="card-copy mt-2"),
            html.Div(className="mt-3", children=[
                dbc.Label("Selected tables (pick 2–5)"),
                dcc.Dropdown(id="ct-tables-selector", multi=True,
                             placeholder="Select tables…", style={"fontSize": "13px"}),
            ]),
            html.Div(id="ct-load-feedback", className="mt-2"),
        ]),

        # ── Hierarchy mode ────────────────────────────────────────────────────
        dbc.Collapse(
            id="ct-hierarchy-collapse",
            is_open=False,
            children=html.Div(className="surface-card mb-3", children=[
                html.Div("Hierarchy mode (optional)", className="card-title-sm mb-1"),
                html.Div(
                    "Fill in column names when tables form a grandparent → parent → child "
                    "hierarchy so AI can generate precise temporal and FK rules.",
                    className="card-copy mb-3",
                ),
                dbc.Row(className="g-3", children=[
                    dbc.Col(md=4, children=[dbc.Label("Grandparent table"),
                        dcc.Dropdown(id="ct-gp-table", placeholder="Level 1 (root)")]),
                    dbc.Col(md=4, children=[dbc.Label("Parent table"),
                        dcc.Dropdown(id="ct-parent-table", placeholder="Level 2")]),
                    dbc.Col(md=4, children=[dbc.Label("Child / product table"),
                        dcc.Dropdown(id="ct-child-table", placeholder="Level 3")]),
                ]),
                dbc.Row(className="g-3 mt-2", children=[
                    dbc.Col(md=3, children=[dbc.Label("GP PK column"),
                        dbc.Input(id="ct-gp-pk", placeholder="e.g. grandparent_id")]),
                    dbc.Col(md=3, children=[dbc.Label("Parent PK column"),
                        dbc.Input(id="ct-parent-pk", placeholder="e.g. parent_id")]),
                    dbc.Col(md=3, children=[dbc.Label("Child PK column"),
                        dbc.Input(id="ct-child-pk", placeholder="e.g. product_id")]),
                    dbc.Col(md=3, children=[dbc.Label("Launch date column"),
                        dbc.Input(id="ct-launch-date-col", placeholder="e.g. launch_date",
                                  value="launch_date")]),
                ]),
                dbc.Row(className="g-3 mt-2", children=[
                    dbc.Col(md=4, children=[dbc.Label("GP FK in parent table"),
                        dbc.Input(id="ct-gp-fk-in-parent", placeholder="e.g. grandparent_id")]),
                    dbc.Col(md=4, children=[dbc.Label("Parent FK in child table"),
                        dbc.Input(id="ct-parent-fk-in-child", placeholder="e.g. parent_id")]),
                    dbc.Col(md=4, children=[dbc.Label("GP FK in child table"),
                        dbc.Input(id="ct-gp-fk-in-child", placeholder="e.g. grandparent_id")]),
                ]),
            ]),
        ),
        dbc.Button("Show hierarchy mode", id="ct-toggle-hierarchy-btn",
                   color="light", size="sm", outline=True, className="mb-3"),

        # ── FK graph ──────────────────────────────────────────────────────────
        html.Div(className="surface-card mb-3", children=[
            html.Div(className="d-flex justify-content-between align-items-center mb-2", children=[
                html.Div("2. FK relationships", className="card-title-sm"),
                dbc.Button("Discover FKs", id="ct-discover-fk-btn",
                           color="secondary", size="sm"),
            ]),
            html.Div(id="ct-fk-graph-panel",
                     children=html.Div("Select tables above and click Discover FKs.",
                                       className="card-copy text-muted")),

            # ── Declare custom FK inline ──────────────────────────────────────
            html.Hr(style={"margin": "12px 0"}),
            html.Div("Declare a custom FK (common with Delta tables that lack UC constraints)",
                     className="card-copy mb-2"),
            dbc.Row(className="g-2 align-items-end", children=[
                dbc.Col(md=3, children=[
                    dbc.Label("Source table.column", style={"fontSize": "11px"}),
                    dbc.Input(id="ct-custom-fk-source",
                              placeholder="catalog.schema.orders.customer_id", size="sm"),
                ]),
                dbc.Col(md=3, children=[
                    dbc.Label("References table.column", style={"fontSize": "11px"}),
                    dbc.Input(id="ct-custom-fk-ref",
                              placeholder="catalog.schema.customers.customer_id", size="sm"),
                ]),
                dbc.Col(md=3, children=[
                    dbc.Label("Constraint name (optional)", style={"fontSize": "11px"}),
                    dbc.Input(id="ct-custom-fk-name",
                              placeholder="fk_orders_customers", size="sm"),
                ]),
                dbc.Col(md=3, className="d-flex align-items-end", children=[
                    dbc.Button("Save FK", id="ct-save-fk-btn",
                               color="secondary", size="sm", className="w-100"),
                ]),
            ]),
            html.Div(id="ct-save-fk-feedback", className="mt-2"),

            # ── FK candidate suggestions from AI/heuristic discovery ──────────
            html.Hr(style={"margin": "12px 0"}),
            html.Div(id="ct-fk-suggestions-container", className="mt-2"),
            dbc.Row(className="g-2 mt-2", children=[
                dbc.Col(md=3, children=[
                    dbc.Button("Approve Selected FKs", id="ct-approve-fk-btn",
                               color="success", size="sm", className="w-100", disabled=True),
                ]),
                dbc.Col(html.Div(id="ct-approve-fk-feedback"), width=True),
            ]),
        ]),

        # ── Lineage-driven QA plan ────────────────────────────────────────────
        html.Div(className="surface-card mb-3", children=[
            dcc.Store(id="ct-lineage-plan-store", data={}),
            html.Div(className="d-flex justify-content-between align-items-center mb-2", children=[
                html.Div("3a. Auto-plan from lineage", className="card-title-sm"),
                dbc.Button("Promote all plan checks as drafts",
                           id="ct-lineage-promote-btn", color="success",
                           size="sm", disabled=True),
            ]),
            html.P(
                "Anchor on any table in the selected set. The planner traces upstream via "
                "Unity Catalog lineage, infers bronze/silver/gold layers, and emits a full "
                "multi-table QA checklist (freshness, referential integrity, temporal "
                "ordering, aggregation reconciliation, thresholds).",
                className="card-copy",
                style={"fontSize": "12px"},
            ),
            dbc.Row(className="g-3 align-items-end", children=[
                dbc.Col(md=6, children=[
                    dbc.Label("Anchor table"),
                    dcc.Dropdown(id="ct-lineage-anchor", placeholder="Pick an anchor (usually gold / final table)"),
                ]),
                dbc.Col(md=3, children=[
                    dbc.Label("Upstream depth"),
                    dcc.Slider(id="ct-lineage-depth", min=1, max=6, step=1, value=4,
                               marks={1: "1", 3: "3", 6: "6"}),
                ]),
                dbc.Col(md=3, className="d-flex align-items-end", children=[
                    dbc.Button("Generate lineage plan", id="ct-lineage-plan-btn",
                               color="primary", size="sm", className="w-100"),
                ]),
            ]),
            html.Div(id="ct-lineage-plan-panel", className="mt-3"),
            html.Div(id="ct-lineage-promote-feedback", className="inline-feedback mt-2"),
        ]),

        # ── AI generate ───────────────────────────────────────────────────────
        html.Div(className="surface-card mb-3", children=[
            html.Div(className="d-flex justify-content-between align-items-center mb-2", children=[
                html.Div("3. AI-generate & save cross-table rules", className="card-title-sm"),
                dbc.Button("Save Selected Rules", id="ct-save-btn",
                           color="primary", size="sm", disabled=True),
            ]),
            dbc.Row(className="g-3 align-items-end", children=[
                dbc.Col(md=9, children=[
                    dbc.Label("Business context"),
                    dbc.Textarea(
                        id="ct-business-context",
                        rows=2,
                        placeholder=(
                            "e.g. 'Every product must belong to exactly one active parent. "
                            "Parents launch before products. Grandparent = brand, parent = category, "
                            "product = SKU.'"
                        ),
                    ),
                ]),
                dbc.Col(md=3, className="d-flex align-items-end", children=[
                    dbc.Button("Generate Rules with AI", id="ct-generate-btn",
                               color="primary", size="sm", className="w-100"),
                ]),
            ]),
            html.Div(id="ct-generate-feedback", className="mt-2"),
            dcc.Loading(type="circle", color=C["primary"], children=[
                html.Div(id="ct-rules-table-container", className="mt-3", children=[
                    empty_state(
                        title="No cross-table rules generated yet",
                        description="Select 2–5 tables above and click 'Generate Rules with AI'.",
                    ),
                ]),
            ]),
            html.Div(id="ct-save-feedback", className="mt-2"),
        ]),

        # ── Active cross-table rules list ─────────────────────────────────────
        html.Div(className="surface-card", children=[
            html.Div(className="d-flex justify-content-between align-items-center mb-2", children=[
                html.Div("Active cross-table rules", className="card-title-sm"),
                dbc.Button("Refresh", id="ct-refresh-btn", color="light", size="sm"),
            ]),
            dcc.Loading(type="circle", color=C["primary"], children=[
                html.Div(id="ct-existing-rules-panel"),
            ]),
        ]),
    ])


def base_rules_page():
    return html.Div([
        page_header(
            'Rules',
            'Manage reusable base rules and AI-generated cross-table rules from a single place.',
            eyebrow='Rule catalog',
        ),

        # ── Tab bar ───────────────────────────────────────────────────────────
        dbc.Tabs(id="rules-tabs", active_tab="tab-base", className="mb-3 rules-tabs", children=[
            dbc.Tab(label="📚 Base Rules", tab_id="tab-base",
                    label_style={"fontWeight": "700", "fontSize": "13px"}),
            dbc.Tab(label="🔗 Cross-Table Rules", tab_id="tab-cross",
                    label_style={"fontWeight": "700", "fontSize": "13px"}),
        ]),

        # Tab-specific controls (filter bar for base rules, full cross-table UI)
        html.Div(id="rules-tab-content"),

        # KPI and data table live here — outside the inner tab switcher so they
        # exist in the DOM immediately when base_rules_page() is rendered and
        # can be populated by refresh_base_rules in the same callback cycle.
        html.Div(id='base-rules-kpis', className='mt-3'),
        html.Div(id='base-rules-table-panel', className='mt-3'),

        # ── Stores shared by both tabs ────────────────────────────────────────
        dcc.Store(id='base-rule-editor-state'),
        dcc.Store(id='base-rule-editor-valid-state'),

        # ── Rule logic studio modal ───────────────────────────────────────────
        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle('Rule logic studio')),
            dbc.ModalBody([
                html.Div(id='base-rule-editor-meta', className='mb-3'),
                dbc.Row([
                    dbc.Col([
                        dbc.Label('Rule description'),
                        dbc.Textarea(id='base-rule-editor-description', rows=3),
                    ], md=12),
                ], className='g-3 mb-3'),
                dbc.Row([
                    dbc.Col([
                        dbc.Label('SQL logic'),
                        dbc.Textarea(id='base-rule-editor-expression', rows=10,
                                     style={'fontFamily': 'ui-monospace, monospace'}),
                        html.Div('Validate or edit the generated SQL predicate before saving.',
                                 className='logic-preview-note'),
                    ], md=12),
                ], className='g-3'),
                html.Div(id='base-rule-editor-feedback', className='inline-feedback mt-3'),
            ]),
            dbc.ModalFooter([
                dbc.Button('Validate rewrite', id='base-rule-editor-validate-btn',
                           color='secondary', className='me-2'),
                dbc.Button('Save rewrite', id='base-rule-editor-save-btn', color='primary'),
            ]),
        ], id='base-rule-editor-modal', is_open=False, size='xl',
           centered=False, class_name='app-modal-shell',
           content_class_name='rule-studio-content',
           backdrop=False, scrollable=True),

        # ── Map rules modal ───────────────────────────────────────────────────
        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle('Map selected rules')),
            dbc.ModalBody([
                dbc.Row([
                    dbc.Col(dbc.Button('Load catalogs', id='rule-map-load-btn',
                                       color='secondary', className='me-2'), width='auto'),
                    dbc.Col(html.Div(id='rule-map-load-feedback', className='inline-feedback'), width=True),
                ], className='g-2 align-items-center mb-3'),
                dbc.Row([
                    dbc.Col([dbc.Label('Catalog'), dcc.Dropdown(id='rule-map-catalog', placeholder='Select catalog')], md=4),
                    dbc.Col([dbc.Label('Schema'), dcc.Dropdown(id='rule-map-schema', placeholder='Select schema')], md=4),
                    dbc.Col([dbc.Label('Table'), dcc.Dropdown(id='rule-map-table', placeholder='Select table')], md=4),
                ], className='g-3 mb-3'),
                dbc.Row([
                    dbc.Col([
                        dbc.Label('Available columns'),
                        dcc.Dropdown(id='rule-map-columns', multi=True, placeholder='Select one or more columns'),
                    ], md=12),
                ], className='g-3 mb-3'),
                html.Div([
                    html.Div('Suggested mappings for selected rules', className='card-title-sm'),
                    html.Div('When the selected rules came from review/onboarding for a specific table, the suggested table and columns are preloaded here.', className='card-copy'),
                    dash_table.DataTable(
                        id='rule-map-draft-table',
                        data=[],
                        columns=[
                            {'name': 'Rule Id', 'id': 'rule_id'},
                            {'name': 'Rule Name', 'id': 'rule_name'},
                            {'name': 'Catalog', 'id': 'catalog_name'},
                            {'name': 'Schema', 'id': 'schema_name'},
                            {'name': 'Table', 'id': 'table_name'},
                            {'name': 'Column', 'id': 'column_name'},
                            {'name': 'Notes', 'id': 'notes'},
                        ],
                        editable=True,
                        row_deletable=True,
                        style_table={'overflowX': 'auto'},
                        style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA',
                                      'fontWeight': '700', 'border': '1px solid #E2E8F0'},
                        style_cell={'backgroundColor': '#FFFFFF', 'color': '#334155',
                                    'border': '1px solid #F1F5F9', 'fontSize': '12px',
                                    'padding': '10px 12px', 'whiteSpace': 'normal', 'height': 'auto'},
                        page_size=8,
                    ),
                ], className='surface-card'),
                dbc.Row([
                    dbc.Col(dbc.Button('Add selected columns to draft list',
                                       id='rule-map-add-draft-btn', color='light'), width='auto'),
                    dbc.Col(html.Div(id='rule-map-draft-feedback', className='inline-feedback'), width=True),
                ], className='g-2 align-items-center mt-3'),
            ]),
            dbc.ModalFooter([
                dbc.Button('Create mappings', id='rule-map-save-btn', color='primary', className='me-2'),
                dbc.Button('Cancel', id='rule-map-cancel-btn', color='secondary'),
            ]),
        ], id='rule-map-modal', is_open=False, size='xl', centered=False, class_name='app-modal-shell', content_class_name='rule-studio-content', backdrop=False, scrollable=True),
    ], className='page-fade')
