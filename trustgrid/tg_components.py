import json
from dash import html, dcc
import dash_bootstrap_components as dbc

try:
    from .tg_config import NAV_ITEMS, C, CARD, get_config_items, get_config_status
except ImportError:
    from tg_config import NAV_ITEMS, C, CARD, get_config_items, get_config_status


def sidebar() -> html.Div:
    primary_links = [
        dbc.NavLink([
            html.Span(icon, className='nav-icon'),
            html.Span(label),
        ], href=href, active='exact', external_link=False, className='side-link')
        for href, icon, label in NAV_ITEMS
    ]

    return html.Div([
        html.Div([
            html.Div('🛡️', className='brand-mark'),
            html.Div([
                html.Div('TrustGrid', className='brand-title'),
                html.Div('Databricks-native quality control plane', className='brand-subtitle'),
            ])
        ], className='brand-wrap'),
        html.Div(
            'Operate the app as an AI-native quality engine: design rules, learn from failures, manage incidents, and let autonomy surface the next best action.',
            className='sidebar-blurb'
        ),
        dbc.Nav(primary_links, vertical=True, pills=True, className='sidebar-nav'),
        html.Div(id='sidebar-token-status', className='sidebar-footer'),
        html.Div(id='sidebar-preflight-status', className='mt-2'),
    ], className='sidebar-shell')


def page_header(title: str, subtitle: str = '', eyebrow: str | None = None, actions=None):
    return html.Div([
        html.Div([
            html.Div(eyebrow or '', className='page-eyebrow') if eyebrow else None,
            html.H2(title, className='page-title'),
            html.P(subtitle, className='page-subtitle') if subtitle else None,
        ]),
        html.Div(actions or [], className='page-actions'),
    ], className='page-header')


def section_intro(title: str, description: str, tip: str | None = None):
    children = [html.H4(title, className='section-title'), html.P(description, className='section-description')]
    if tip:
        children.append(html.Div(tip, className='section-tip'))
    return html.Div(children, className='section-intro')


def kpi_card(label: str, value, icon: str, tone: str = 'primary'):
    color = {
        'primary': C['primary'], 'success': C['success'], 'warning': C['warning'],
        'danger': C['danger'], 'secondary': C['secondary'], 'purple': C['purple']
    }.get(tone, C['primary'])
    return html.Div([
        html.Div(icon, className='kpi-icon', style={'background': color + '18', 'color': color}),
        html.Div(str(value), className='kpi-value', style={'color': color}),
        html.Div(label, className='kpi-label'),
    ], className='kpi-card card-hover clickable')


def status_chip(label: str, state: str):
    tone_map = {'ready': 'success', 'blocked': 'warning', 'active': 'primary', 'review': 'warning', 'danger': 'danger'}
    tone = tone_map.get(state.lower(), 'primary')
    return dbc.Badge(label, color=tone, pill=True, className='status-chip')


def config_status_banner(token: str = "", warehouse_id: str = ""):
    """Static deployment readiness — env-var values at startup."""
    _IMPACT = {
        "Databricks host":                   "SQL runs, UC browsing, and monitoring will not work.",
        "Databricks token":                  "All Databricks operations require a valid PAT or OAuth token.",
        "SQL warehouse / HTTP path":         "Rule execution and metrics collection are unavailable.",
        "OpenAI API key":                    "OpenAI provider for AI suggestions will be unavailable.",
        "Anthropic API key":                 "Anthropic provider for AI suggestions will be unavailable.",
        "Databricks model endpoint (serving)": "Serving-endpoint AI mode is unavailable.",
        "Databricks AI Gateway URL":         "AI Gateway mode is unavailable.",
        "Unity Catalog access ready":        "Table browsing and lineage discovery will not work.",
        "SQL execution ready":               "Cannot run rules or collect quality metrics.",
        "AI suggestions ready":              "AI rule suggestions, RCA, and cross-table generation are disabled.",
        "Jira Integration":                  "Ticketing and issue tracking will be disabled.",
        "Slack Integration":                 "Real-time notifications and alerts will be disabled.",
    }
    rows = []
    for name, ok in get_config_items(token=token, warehouse_id=warehouse_id):
        impact = _IMPACT.get(name, "")
        rows.append(
            html.Div([
                html.Div([
                    html.Span(name, className='config-key'),
                    html.Div(impact, style={"fontSize": "11px", "color": "#64748B", "marginTop": "2px"})
                    if not ok else None,
                ]),
                dbc.Badge('✓ Available' if ok else '✗ Missing',
                          color='success' if ok else 'danger',
                          className='status-chip'),
            ], className='config-row', style={"alignItems": "flex-start", "padding": "8px 0",
                                              "borderBottom": "1px solid #F1F5F9"})
        )
    return html.Div([
        html.P(
            "These values are read from environment variables at startup. "
            "Set them in your .env file or deployment config and restart.",
            className='card-copy mb-3',
        ),
        html.Div(rows, className='config-grid'),
    ])


def feature_readiness_card():
    """Static feature readiness based on env-var config."""
    s = get_config_status()
    _NEEDS = {
        'SQL connection':        'DATABRICKS_HOST + DATABRICKS_TOKEN + DATABRICKS_WAREHOUSE_ID',
        'Unity Catalog browsing': 'DATABRICKS_HOST + DATABRICKS_TOKEN',
        'Monitoring activation': 'SQL connection (above)',
        'AI suggestions':        'Any of: OPENAI_API_KEY, ANTHROPIC_API_KEY, DATABRICKS_MODEL_ENDPOINT, or DATABRICKS_AI_GATEWAY_URL',
    }
    items = [
        ('SQL connection',        s.sql_ready),
        ('Unity Catalog browsing', s.uc_ready),
        ('Monitoring activation', s.monitoring_ready),
        ('AI suggestions',        s.ai_ready),
    ]
    rows = []
    for name, ok in items:
        rows.append(html.Div([
            html.Div([
                html.Span(name, className='config-key'),
                html.Div(f"Requires: {_NEEDS[name]}" if not ok else "",
                         style={"fontSize": "11px", "color": "#D97706", "marginTop": "2px"}),
            ]),
            dbc.Badge('✓ Ready' if ok else '⚠ Blocked',
                      color='success' if ok else 'warning',
                      className='status-chip'),
        ], className='config-row', style={"alignItems": "flex-start", "padding": "8px 0",
                                          "borderBottom": "1px solid #F1F5F9"}))
    return html.Div(rows)


def _readiness_row(label: str, ok: bool, detail: str = "", fix_href: str = "") -> html.Div:
    detail_el = None
    if detail:
        if fix_href:
            detail_el = html.Div([
                html.Span(detail, style={"fontSize": "11px", "color": "#64748B"}),
                html.Span(" → ", style={"fontSize": "11px", "color": "#94A3B8"}),
                dcc.Link("Fix in Settings", href=fix_href,
                         style={"fontSize": "11px", "color": "#4F46E5", "fontWeight": "600"}),
            ], style={"marginTop": "2px"})
        else:
            detail_el = html.Div(detail, style={"fontSize": "11px", "color": "#64748B", "marginTop": "2px"})
    return html.Div([
        html.Div([
            html.Span(label, className='config-key'),
            detail_el,
        ]),
        dbc.Badge('✓ Ready' if ok else '✗ Missing',
                  color='success' if ok else 'danger', className='status-chip'),
    ], className='config-row', style={"alignItems": "flex-start", "padding": "7px 0",
                                      "borderBottom": "1px solid #F1F5F9"})


def session_readiness_panel(token: str = "", warehouse_id: str = "",
                             ai_provider: str = "", ai_mode: str = "",
                             serving_endpoint: str = "", gateway_url: str = "",
                             gateway_model: str = "") -> html.Div:
    """Dynamic panel that reflects what is live in the session right now."""
    from trustgrid.tg_config import (DB_HOST, DB_TOKEN_ENV, WAREHOUSE_ID,
                                  OPENAI_API_KEY, ANTHROPIC_API_KEY,
                                  DATABRICKS_MODEL_ENDPOINT, DATABRICKS_AI_GATEWAY_URL,
                                  DATABRICKS_AI_GATEWAY_MODEL, get_tg_catalog, get_tg_schema)
    eff_token = (token or DB_TOKEN_ENV or "").strip()
    eff_warehouse = (warehouse_id or WAREHOUSE_ID or "").strip()
    eff_host = bool(DB_HOST)

    has_token = bool(eff_token)
    has_warehouse = bool(eff_warehouse)
    sql_ok = eff_host and has_token and has_warehouse
    uc_ok = eff_host and has_token

    # AI readiness — session values take priority, fall back to yaml-resolved constants
    provider = (ai_provider or "databricks").lower()
    mode = (ai_mode or "serving_endpoint").lower()
    if provider == "openai":
        ai_ok = bool(OPENAI_API_KEY)
        ai_detail = "Set OPENAI_API_KEY env var or provide it via runtime scope variable" if not ai_ok else ""
    elif provider == "anthropic":
        ai_ok = bool(ANTHROPIC_API_KEY)
        ai_detail = "Set ANTHROPIC_API_KEY env var or provide it via runtime scope variable" if not ai_ok else ""
    elif mode == "ai_gateway":
        gw = (gateway_url or DATABRICKS_AI_GATEWAY_URL or "").strip()
        gm = (gateway_model or DATABRICKS_AI_GATEWAY_MODEL or "").strip()
        ai_ok = bool(eff_token and gw and gm)
        ai_detail = "" if ai_ok else "Token + Gateway URL + Model name required"
    else:
        ep = (serving_endpoint or DATABRICKS_MODEL_ENDPOINT or "").strip()
        ai_ok = bool(eff_token and eff_host and ep)
        ai_detail = "" if ai_ok else "Token + Host + Serving endpoint required"

    # TG catalog/schema status
    catalog_label = f"TG tables: {get_tg_catalog()}.{get_tg_schema()}"

    rows = [
        _readiness_row("Databricks host", eff_host,
                       "" if eff_host else "Set DATABRICKS_HOST — check config.yaml or env var",
                       fix_href="/settings"),
        _readiness_row("Session token", has_token,
                       "" if has_token else "Paste your PAT in Settings → Runtime Config",
                       fix_href="/settings"),
        _readiness_row("SQL warehouse", has_warehouse,
                       "" if has_warehouse else "Fetch warehouses and save one in Settings",
                       fix_href="/settings"),
        _readiness_row("SQL execution", sql_ok,
                       "" if sql_ok else "Host + token + warehouse all required"),
        _readiness_row("Unity Catalog", uc_ok,
                       "" if uc_ok else "Host + token required"),
        _readiness_row(f"AI ({provider}/{mode})", ai_ok, ai_detail,
                       fix_href="/settings" if not ai_ok else ""),
        _readiness_row(catalog_label, True, ""),
    ]

    all_ok = all([eff_host, has_token, has_warehouse, sql_ok, uc_ok, ai_ok])
    if all_ok:
        summary = dbc.Alert("All systems ready — you're good to go.", color="success", className="mb-3 py-2")
    else:
        summary = dbc.Alert([
            html.Strong("Some features are unavailable. "),
            "Fix the items marked below — click 'Fix in Settings' to jump directly to the relevant section.",
        ], color="warning", className="mb-3 py-2")
    return html.Div([summary, html.Div(rows, className='config-grid')])


def empty_state(title: str, description: str, action_text: str | None = None, href: str | None = None):
    action = dcc.Link(action_text, href=href, className='empty-action') if action_text and href else None
    return html.Div([
        html.Div('✨', className='empty-icon'),
        html.H4(title, className='empty-title'),
        html.P(description, className='empty-copy'),
        action,
    ], className='empty-state surface-card')


def db_error_page(title: str, err: Exception | None = None):
    return empty_state(title, str(err) if err else 'Unexpected error. Check Databricks connectivity and try again.')


def table_card(title: str, body, footer=None):
    return html.Div([
        html.Div(title, className='card-title-sm'),
        body,
        footer or html.Div(),
    ], className='surface-card card-hover fade-in')

def credential_help_modal():
    """Modal explaining all env var names, scope reference format, and Databricks Apps resource bindings."""
    def _var_row(name, desc, example=""):
        return html.Tr([
            html.Td(html.Code(name, style={"fontSize": "11px", "whiteSpace": "nowrap"}),
                    style={"padding": "6px 10px", "verticalAlign": "top"}),
            html.Td(desc, style={"padding": "6px 10px", "fontSize": "12px", "verticalAlign": "top"}),
            html.Td(html.Code(example, style={"fontSize": "11px"}) if example else "",
                    style={"padding": "6px 10px", "verticalAlign": "top"}),
        ])

    env_vars = [
        ("DATABRICKS_TOKEN", "Personal Access Token (PAT) for Databricks workspace", "dapi…"),
        ("DATABRICKS_HOST", "Workspace URL including https://", "https://adb-xxx.azuredatabricks.net"),
        ("DATABRICKS_WAREHOUSE_ID", "SQL Warehouse ID (e-format)", "abcdef1234567890"),
        ("DATABRICKS_MODEL_ENDPOINT", "Serving endpoint name for AI (serving_endpoint mode)", "databricks-meta-llama-3-3-70b-instruct"),
        ("DATABRICKS_AI_MODE", "AI access mode: serving_endpoint or ai_gateway", "serving_endpoint"),
        ("DATABRICKS_AI_GATEWAY_URL", "Base URL of your AI Gateway", "https://…/ai-gateway/…"),
        ("DATABRICKS_AI_GATEWAY_MODEL", "Model/route name inside the gateway", "llama-3-3-70b"),
        ("DATABRICKS_OPENAI_KEY", "OpenAI API key (when provider = openai)", "sk-…"),
        ("ANTHROPIC_API_KEY", "Anthropic API key (when provider = anthropic)", "sk-ant-…"),
        ("JIRA_URL", "JIRA base URL for issue creation (optional)", "https://myorg.atlassian.net"),
    ]

    return dbc.Modal([
        dbc.ModalHeader(dbc.ModalTitle("🔑 Credential Configuration Reference")),
        dbc.ModalBody([
            html.P([
                "Configure credentials via ",
                html.Strong("environment variables"),
                ", a ",
                html.Strong("config.yaml / env defaults"),
                " file, or ",
                html.Strong("Databricks secret scopes"),
                ". Environment variables always take highest priority.",
            ], style={"fontSize": "13px"}),

            # ── Environment Variables ──────────────────────────────────────────
            html.H6("Environment Variables", className="mt-3 mb-2"),
            html.Div(
                html.Table([
                    html.Thead(html.Tr([
                        html.Th("Variable Name", style={"padding": "6px 10px", "fontSize": "12px"}),
                        html.Th("Purpose", style={"padding": "6px 10px", "fontSize": "12px"}),
                        html.Th("Example Value", style={"padding": "6px 10px", "fontSize": "12px"}),
                    ])),
                    html.Tbody([_var_row(*r) for r in env_vars]),
                ], style={"width": "100%", "borderCollapse": "collapse",
                          "border": "1px solid #E2E8F0"}),
                style={"overflowX": "auto"},
            ),

            # ── Databricks Secret Scope ────────────────────────────────────────
            html.H6("Databricks Secret Scope References", className="mt-4 mb-2"),
            html.P([
                "Instead of hardcoding values, use a secret scope reference in ",
                html.Code("config.yaml (startup defaults only)"),
                ":",
            ], style={"fontSize": "13px"}),
            dbc.Card(dbc.CardBody(
                html.Pre(
                    "databricks_token: scope:my-scope/databricks-token\n"
                    "databricks_ai_gateway_url: scope:my-scope/ai-gateway-url\n"
                    "databricks_ai_gateway_model: scope:my-scope/ai-gateway-model",
                    style={"fontSize": "12px", "margin": 0, "background": "transparent"},
                )
            ), className="mb-3"),
            html.P([
                "Format: ",
                html.Code("scope:SCOPE_NAME/SECRET_KEY"),
                " — the app resolves this to the env var ",
                html.Code("SECRET_<SCOPE>_<KEY>"),
                " (hyphens → underscores, uppercase). "
                "Databricks Apps injects secret scope bindings as env vars automatically.",
            ], style={"fontSize": "12px"}),

            # ── Databricks Apps Resource Bindings ─────────────────────────────
            html.H6("Databricks Apps Resource Bindings", className="mt-4 mb-2"),
            html.P(
                "When deploying as a Databricks App, add resource bindings in app.yaml. "
                "The injected env var names must match what this app expects:",
                style={"fontSize": "13px"},
            ),
            dbc.Card(dbc.CardBody(
                html.Pre(
                    "resources:\n"
                    "  - name: databricks-token\n"
                    "    secret:\n"
                    "      scope: my-scope\n"
                    "      key: databricks-token\n"
                    "      permission: READ\n"
                    "    env_var: DATABRICKS_TOKEN\n"
                    "\n"
                    "  - name: ai-gateway-url\n"
                    "    secret:\n"
                    "      scope: my-scope\n"
                    "      key: ai-gateway-url\n"
                    "      permission: READ\n"
                    "    env_var: DATABRICKS_AI_GATEWAY_URL",
                    style={"fontSize": "11px", "margin": 0, "background": "transparent"},
                )
            ), className="mb-3"),
            dbc.Alert([
                html.Strong("Tip: "),
                "Name your secret keys exactly like the env var names above "
                "(e.g. key: ",
                html.Code("databricks-token"),
                " → env var ",
                html.Code("DATABRICKS_TOKEN"),
                ") — this makes the binding config self-documenting.",
            ], color="info", style={"fontSize": "12px"}),
        ]),
        dbc.ModalFooter(
            dbc.Button("Close", id="cred-help-close-btn", color="secondary", outline=True)
        ),
    ], id="cred-help-modal", is_open=False, size="xl", scrollable=True)


def _ai_config_inline_section():
    """
    Render the AI provider/mode dropdowns.
    If gateway URL + model are already configured in YAML/env, show a green
    'configured via config' notice and skip the serving-endpoint dropdown.
    If serving endpoint is pre-configured, skip the gateway fields.
    The user can still override by selecting a different mode.
    """
    from trustgrid.tg_config import (
        DATABRICKS_AI_MODE, DATABRICKS_AI_GATEWAY_URL, DATABRICKS_AI_GATEWAY_MODEL,
        DATABRICKS_MODEL_ENDPOINT,
    )

    gw_preconfigured = bool(DATABRICKS_AI_GATEWAY_URL and DATABRICKS_AI_GATEWAY_MODEL)
    ep_preconfigured = bool(DATABRICKS_MODEL_ENDPOINT)

    # Determine effective mode and show a notice when pre-configured
    notice = None
    if gw_preconfigured:
        notice = dbc.Alert([
            html.Strong("AI Gateway pre-configured from config.yaml/env. "),
            html.Span(f"URL: {DATABRICKS_AI_GATEWAY_URL[:60]}{'…' if len(DATABRICKS_AI_GATEWAY_URL) > 60 else ''}  |  Model: {DATABRICKS_AI_GATEWAY_MODEL}"),
            html.Br(),
            html.Small("Use 'Validate AI Access' to confirm. Override below only if you want a different endpoint for this session."),
        ], color="success", className="py-2 mb-3", style={"fontSize": "12px"})
    elif ep_preconfigured:
        notice = dbc.Alert([
            html.Strong("Serving endpoint pre-configured from config.yaml/env. "),
            html.Span(f"Endpoint: {DATABRICKS_MODEL_ENDPOINT}"),
            html.Br(),
            html.Small("Use 'Validate AI Access' to confirm. Override below only if needed for this session."),
        ], color="success", className="py-2 mb-3", style={"fontSize": "12px"})

    default_mode = DATABRICKS_AI_MODE if DATABRICKS_AI_MODE else (
        "ai_gateway" if gw_preconfigured else "serving_endpoint"
    )

    return html.Div([
        notice,
        dbc.Label("AI Provider"),
        dcc.Dropdown(
            id="admin-ai-provider-dropdown",
            options=[
                {"label": "Databricks", "value": "databricks"},
                {"label": "OpenAI", "value": "openai"},
                {"label": "Anthropic", "value": "anthropic"},
            ],
            value="databricks",
            className="mb-3",
        ),
        dbc.Label("Databricks AI Mode"),
        dcc.Dropdown(
            id="admin-dbx-ai-mode-dropdown",
            options=[
                {"label": "Workspace Serving Endpoint", "value": "serving_endpoint"},
                {"label": "AI Gateway", "value": "ai_gateway"},
            ],
            value=default_mode,
            className="mb-3",
        ),
    ])


def runtime_scope_variables_card():
    return dbc.Card(
        dbc.CardBody([
            html.Div(className="d-flex justify-content-between align-items-center mb-3", children=[
                html.H5("Scope Variables", className="mb-0"),
                dbc.Badge("Session only", color="warning", className="status-chip"),
            ]),
            html.P("Create runtime aliases for secrets and environment-specific values. Values are kept only in app memory and are cleared on restart or redeploy.", className="text-muted mb-3"),
            dbc.Row([
                dbc.Col([
                    dbc.Label("Alias name"),
                    dbc.Input(id="scope-alias-input", placeholder="databricks_token or slack_webhook_ops"),
                ], md=4),
                dbc.Col([
                    dbc.Label("Type"),
                    dcc.Dropdown(id="scope-type-input", options=[
                        {"label": "Token", "value": "token"},
                        {"label": "Warehouse", "value": "warehouse"},
                        {"label": "Webhook", "value": "webhook"},
                        {"label": "Endpoint", "value": "endpoint"},
                        {"label": "Model", "value": "model"},
                        {"label": "Secret", "value": "secret"},
                    ], value="secret", clearable=False),
                ], md=3),
                dbc.Col([
                    dbc.Label("Value"),
                    dbc.Input(id="scope-value-input", type="password", placeholder="Stored only in runtime memory"),
                ], md=5),
            ], className="g-3 mb-3"),
            dbc.Row([
                dbc.Col(dbc.Button("Save scope variable", id="scope-save-btn", color="primary"), width="auto"),
                dbc.Col(html.Div(id="scope-save-msg", className="inline-feedback"), width=True),
            ], className="g-2 align-items-center mb-3"),
            html.Div(id="scope-variable-table"),
        ]),
        className="mb-3",
    )


def readiness_center_card(readiness: dict | None = None):
    readiness = readiness or {}
    checks = readiness.get("checks", [])
    rows = []
    for item in checks:
        rows.append(html.Div([
            html.Div([
                html.Div(item.get("label", ""), className="config-key"),
                html.Div(item.get("detail", ""), className="card-copy", style={"fontSize": "11px"}),
            ]),
            dbc.Badge("Ready" if item.get("ready") else "Needs input", color="success" if item.get("ready") else "warning", className="status-chip"),
        ], className="config-row", style={"alignItems": "flex-start", "padding": "8px 0", "borderBottom": "1px solid #F1F5F9"}))
    return dbc.Card(dbc.CardBody([
        html.Div(className="d-flex justify-content-between align-items-center mb-3", children=[
            html.H5("Startup Readiness Center", className="mb-0"),
            dbc.Badge(f"{readiness.get('ready_count', 0)}/{readiness.get('total_count', 0)} ready", color="primary", className="status-chip"),
        ]),
        dbc.Alert(readiness.get("summary", "Run readiness checks to see missing dependencies."), color="success" if readiness.get("overall_ready") else "warning", className="py-2"),
        html.Div(rows or [html.Div("No readiness checks loaded yet.", className="card-copy")], className="config-grid"),
    ]), className="mb-3")


def admin_runtime_config_card():
    from trustgrid.tg_config import (
        DATABRICKS_AI_GATEWAY_MODEL,
        DATABRICKS_AI_GATEWAY_URL,
        DATABRICKS_MODEL_ENDPOINT,
        get_tg_catalog,
        get_tg_schema,
        TG_AUTO_CREATE_TABLES,
        ENGINEER_MODE,
    )
    ai_preconfigured = bool((DATABRICKS_AI_GATEWAY_URL and DATABRICKS_AI_GATEWAY_MODEL) or DATABRICKS_MODEL_ENDPOINT)
    ai_summary = dbc.Alert(
        [
            html.Strong('AI model access is pre-configured. '),
            html.Span('Open the AI access popup to validate it or override the runtime target for this session only.'),
        ],
        color='success', className='py-2 mb-3', style={'fontSize': '12px'}
    ) if ai_preconfigured else dbc.Alert(
        [
            html.Strong('AI model access still needs runtime input. '),
            html.Span('Open the AI access popup and enter the Databricks AI endpoint or gateway details for this session.'),
        ],
        color='warning', className='py-2 mb-3', style={'fontSize': '12px'}
    )
    return dbc.Card(
        dbc.CardBody(
            [
                html.Div(className="d-flex justify-content-between align-items-center mb-3", children=[
                    html.H5("Runtime Configuration", className="mb-0"),
                    dbc.Button("🔑 Credential Help", id="open-cred-help-modal",
                               color="light", size="sm", outline=True),
                ]),
                html.P(
                    "Use scope variables or attached app resources to test connectivity and choose a SQL warehouse without exposing plaintext secrets to the browser.",
                    className="text-muted mb-3",
                ),

                dbc.Label("Databricks Token (stored only in server runtime)"),
                dbc.Input(
                    id="admin-token-input",
                    type="password",
                    placeholder="Paste PAT for this session",
                    className="mb-3",
                ),

                dbc.Button(
                    "Save Token Alias",
                    id="admin-save-token-btn",
                    color="primary",
                    className="me-2 mb-3",
                ),

                html.Hr(),

                dbc.Label("Available SQL Warehouses"),
                dbc.Row(
                    [
                        dbc.Col(
                            dbc.Button(
                                "Fetch Warehouses",
                                id="admin-fetch-warehouses-btn",
                                color="secondary",
                                className="mb-2",
                            ),
                            width="auto",
                        ),
                    ],
                    className="mb-2",
                ),

                dcc.Dropdown(
                    id="admin-warehouse-dropdown",
                    options=[],
                    placeholder="Select a SQL warehouse",
                    className="mb-3",
                ),

                dbc.Button(
                    "Save Active Warehouse",
                    id="admin-save-warehouse-btn",
                    color="primary",
                    className="me-2",
                ),
                dbc.Button(
                    "Test SQL Connection",
                    id="admin-test-sql-btn",
                    color="success",
                    className="me-2",
                ),
                html.Hr(),

                html.H5("AI Model Access", className="mb-2"),
                ai_summary,
                dbc.Row([
                    dbc.Col(dbc.Button('Open AI Model Access', id='open-admin-ai-modal', color='primary', className='me-2'), width='auto'),
                    dbc.Col(html.Div(id='admin-ai-summary-inline', className='card-copy', style={'fontSize': '12px'}), width=True),
                ], className='g-2 align-items-center mb-2'),

                html.Div(id="admin-runtime-config-msg", className="mt-3"),
                html.Div(id="admin-session-token-status", className="mt-2"),
                html.Div(id="admin-sql-test-result", className="mt-2"),

                html.Hr(),

                # ── TG Storage ──────────────────────────────────────────────
                html.H5("TG Storage — catalog & schema for internal tables",
                        className="mb-2"),
                html.P(
                    "TrustGrid writes rules, runs, metrics, incidents, and "
                    "decisions into these Delta tables. If the tables don't "
                    "exist and you don't grant create permission, the app will "
                    "surface 'TABLE_OR_VIEW_NOT_FOUND' errors.",
                    className="text-muted mb-3",
                    style={"fontSize": "12px"},
                ),
                dbc.Alert([
                    html.Strong("Resolved target: "),
                    html.Code(f"{get_tg_catalog()}.{get_tg_schema()}"),
                    html.Span(" — values below override for the next restart.",
                              className="text-muted ms-2", style={"fontSize": "11px"}),
                ], color="light", className="py-2 mb-3", style={"fontSize": "12px"}),
                dbc.Row([
                    dbc.Col([
                        dbc.Label("TG Catalog"),
                        dbc.Input(id="cfg-trustgrid-catalog-input", value=get_tg_catalog(),
                                  placeholder="my_catalog"),
                    ], md=6),
                    dbc.Col([
                        dbc.Label("TG Schema"),
                        dbc.Input(id="cfg-trustgrid-schema-input", value=get_tg_schema(),
                                  placeholder="qa_engine"),
                    ], md=6),
                ], className="g-3 mb-3"),
                dbc.Checklist(
                    options=[{
                        "label": " Allow TrustGrid to CREATE missing tables on boot",
                        "value": "on",
                    }],
                    value=(["on"] if TG_AUTO_CREATE_TABLES else []),
                    id="cfg-trustgrid-auto-create",
                    switch=True,
                    className="mb-2",
                ),
                html.Div(
                    "When enabled, the app runs DDL at startup to create any "
                    "missing TrustGrid tables under the catalog/schema above. "
                    "Requires CREATE privilege. Disable in production after "
                    "first-time setup.",
                    className="text-muted mb-3",
                    style={"fontSize": "11px"},
                ),
                dbc.Button("Save TG storage to config.yaml",
                           id="cfg-save-trustgrid-yaml-btn",
                           color="primary",
                           size="sm",
                           className="me-2"),
                dbc.Button("Bootstrap tables now",
                           id="cfg-bootstrap-now-btn",
                           color="secondary",
                           size="sm",
                           outline=True),
                html.Div(id="cfg-trustgrid-yaml-msg", className="mt-2"),
                html.Div(id="cfg-bootstrap-msg", className="mt-2"),

                html.Hr(),

                # ── Engineer Mode ────────────────────────────────────────────
                html.H5("AI Engineer Mode", className="mb-2"),
                html.P(
                    "When ON, TrustGrid runs as an autonomous AI engineer: "
                    "scheduled auto-discovery, threshold-driven Slack/Jira "
                    "routing, auto-promote of high-confidence rules, autonomy "
                    "cycles via the background scheduler. Default OFF — UI "
                    "stays advisory and operators stay in control.",
                    className="text-muted mb-2",
                    style={"fontSize": "12px"},
                ),
                dbc.Checklist(
                    options=[{
                        "label": " Engineer Mode (autonomous AI operations)",
                        "value": "on",
                    }],
                    value=(["on"] if ENGINEER_MODE else []),
                    id="cfg-engineer-mode",
                    switch=True,
                    className="mb-2",
                ),
                dbc.Button("Save Engineer Mode to config.yaml",
                           id="cfg-save-engineer-btn",
                           color="primary",
                           size="sm"),
                html.Div(id="cfg-engineer-msg", className="mt-2"),
            ]
        ),
        className="mb-3",
    )

def admin_ai_access_modal():
    return dbc.Modal([
        dbc.ModalHeader(dbc.ModalTitle('AI Model Access')),
        dbc.ModalBody([
            _ai_config_inline_section(),
            html.Div(id="admin-dbx-ai-config-panel"),
            dbc.Row([
                dbc.Col(dbc.Button(
                    "Fetch Serving Endpoints",
                    id="admin-fetch-serving-endpoints-btn",
                    color="light",
                    className="me-2 mt-2",
                    size="sm",
                ), width='auto'),
                dbc.Col(dbc.Button(
                    "Save AI Settings",
                    id="admin-save-ai-settings-btn",
                    color="primary",
                    className="me-2 mt-2",
                ), width='auto'),
                dbc.Col(dbc.Button(
                    "Validate AI Access",
                    id="admin-validate-ai-settings-btn",
                    color="secondary",
                    className="mt-2",
                ), width='auto'),
            ], className='g-2 align-items-center'),
            html.Div(id="admin-ai-config-msg", className="mt-3"),
        ]),
        dbc.ModalFooter(dbc.Button('Close', id='admin-ai-close-btn', color='secondary')),
    ], id='admin-ai-modal', is_open=False, size='xl', centered=False,
       class_name='app-modal-shell', content_class_name='rule-studio-content',
       backdrop=False, scrollable=True)

def run_compute_config_card(mode: str, workflow_defaults: dict | None = None, cluster_options: list | None = None):
    defaults = workflow_defaults or {}
    cluster_options = cluster_options or []

    if mode == 'sql_warehouse':
        return dbc.Alert('SQL Warehouse mode will execute immediately using the active warehouse.', color='light')

    if mode == 'notebook_job':
        default_job_id = defaults.get('job_id', '')
        default_notebook_path = defaults.get('notebook_path', '')
        default_params = defaults.get('base_parameters', '')

        return html.Div([
            html.Div('Notebook job configuration', className='card-title-sm'),
            dbc.Row([
                dbc.Col([
                    dbc.Label('Existing workflow / job id'),
                    dbc.Input(
                        id='run-job-id',
                        value=default_job_id,
                        placeholder='Configured Databricks job id',
                    ),
                ], md=4),
                dbc.Col([
                    dbc.Label('Notebook path'),
                    dbc.Input(
                        id='run-notebook-path',
                        value=default_notebook_path,
                        placeholder='/Workspace/Shared/trustgrid/run_rules',
                        type="hidden",
                    ),
                ], md=5),
                dbc.Col([
                    dbc.Label('Create job if missing'),
                    dcc.Dropdown(
                        id='run-create-job-if-missing',
                        options=[
                            {'label': 'Yes', 'value': 'yes'},
                            {'label': 'No', 'value': 'no'},
                        ],
                        value='yes' if not default_job_id else 'no',
                        clearable=False,
                    ),
                ], md=3),
            ], className='g-3'),
            dbc.Row([
                dbc.Col([
                    dbc.Label('Base parameters (JSON)'),
                    dbc.Textarea(
                        id='run-job-params',
                        value=default_params if isinstance(default_params, str) else json.dumps(default_params or {}, indent=2),
                        rows=4,
                    ),
                ], md=12),
            ], className='g-3 mt-1'),
        ], className='surface-card')

    if mode == 'dedicated_compute':
        default_cluster_id = defaults.get('cluster_id', '')
        return html.Div([
            html.Div('Dedicated compute configuration', className='card-title-sm'),
            dbc.Row([
                dbc.Col([
                    dbc.Label('Configured cluster'),
                    dbc.Input(
                        id='run-default-cluster-id',
                        value=default_cluster_id,
                        disabled=True,
                    ),
                ], md=4),
                dbc.Col([
                    dbc.Label('Select cluster override'),
                    dcc.Dropdown(
                        id='run-cluster-select',
                        options=cluster_options,
                        placeholder='Select an existing cluster',
                    ),
                ], md=8),
            ], className='g-3'),
        ], className='surface-card')

    return html.Div()

def ai_access_config_card(mode: str, serving_options: list | None = None, gateway_url: str = "", gateway_model: str = ""):
    """Render BOTH the serving-endpoint dropdown AND the AI-gateway inputs in
    the same tree, hiding the inactive set with display:none.

    Why: every save/validate callback in `trustgrid.callbacks.ai_settings` references
    all three components via State.  Dash's renderer throws
    `ReferenceError: A nonexistent object was used in an State of a Dash callback`
    when any referenced component is missing from the live layout — and that
    error aborts the entire callback, so "Save AI Settings" silently fails.
    Keeping all controls mounted (just hidden) makes State references valid
    regardless of which mode the user has selected.
    """
    serving_options = serving_options or []
    show_gateway = (mode == "ai_gateway")
    gateway_style = {} if show_gateway else {"display": "none"}
    serving_style = {"display": "none"} if show_gateway else {}

    return html.Div([
        html.Div([
            dbc.Label("Workspace Serving Endpoint"),
            dcc.Dropdown(
                id="admin-dbx-serving-endpoint-dropdown",
                options=serving_options,
                placeholder="Select serving endpoint",
            ),
        ], style=serving_style),
        html.Div([
            dbc.Label("AI Gateway Base URL"),
            dbc.Input(
                id="admin-dbx-gateway-url-input",
                value=gateway_url,
                placeholder="https://<gateway>.ai-gateway.cloud.databricks.com",
                className="mb-3",
            ),
            dbc.Label("AI Gateway Model / Endpoint Name"),
            dbc.Input(
                id="admin-dbx-gateway-model-input",
                value=gateway_model,
                placeholder="databricks-gpt-5-4",
            ),
        ], style=gateway_style),
    ])


def pre_flight_banner(requires: list[str], token: str = "", warehouse_id: str = "",
                      ai_ready: bool = False) -> html.Div | None:
    """
    Inline warning banner for a specific page.
    `requires` is a subset of: ['token', 'warehouse', 'ai'].
    Returns None when everything needed is satisfied — callers render nothing.
    """
    from trustgrid.tg_config import DB_HOST, DB_TOKEN_ENV, WAREHOUSE_ID
    eff_token = (token or DB_TOKEN_ENV or "").strip()
    eff_warehouse = (warehouse_id or WAREHOUSE_ID or "").strip()
    eff_host = bool(DB_HOST)

    items: list = []  # list of html children for each action line

    if 'token' in requires and not eff_token:
        items.append(html.Li([
            "No session token — ",
            dcc.Link("go to Settings → paste your Databricks PAT", href="/settings",
                     style={"color": "#D97706", "fontWeight": "600"}),
        ]))
    if 'warehouse' in requires and not eff_warehouse:
        items.append(html.Li([
            "No SQL warehouse selected — ",
            dcc.Link("go to Settings → Fetch Warehouses and save one", href="/settings",
                     style={"color": "#D97706", "fontWeight": "600"}),
        ]))
    if 'ai' in requires and not ai_ready:
        items.append(html.Li([
            "AI not configured — ",
            dcc.Link("go to Settings → AI Model Access", href="/settings",
                     style={"color": "#D97706", "fontWeight": "600"}),
        ]))
    if 'host' in requires and not eff_host:
        items.append(html.Li([
            "DATABRICKS_HOST not set — ",
            dcc.Link("go to Settings → load a runtime host/token/warehouse configuration", href="/settings",
                     style={"color": "#D97706", "fontWeight": "600"}),
        ]))

    if not items:
        return None

    return dbc.Alert(
        [
            html.Strong("Action required before using this page: "),
            html.Ul(items, className="mb-0 mt-1",
                    style={"paddingLeft": "18px", "fontSize": "12px"}),
        ],
        color="warning",
        className="mb-3 preflight-alert",
        style={"borderRadius": "14px"},
    )


def sidebar_health_chip(token: str = "", warehouse_id: str = "") -> html.Div:
    """Compact health indicator for the sidebar footer."""
    from trustgrid.tg_config import DB_HOST, DB_TOKEN_ENV, WAREHOUSE_ID
    eff_token = (token or DB_TOKEN_ENV or "").strip()
    has_host = bool(DB_HOST)
    has_wh = bool((warehouse_id or WAREHOUSE_ID or "").strip())

    if eff_token and has_host and has_wh:
        dot_color = "#16A34A"
        label = "Connected"
    elif eff_token and has_host:
        dot_color = "#D97706"
        label = "No warehouse"
    elif eff_token:
        dot_color = "#D97706"
        label = "Token set, host missing"
    else:
        dot_color = "#DC2626"
        label = "No token — limited mode"

    return html.Div([
        html.Span(style={
            "display": "inline-block", "width": "8px", "height": "8px",
            "borderRadius": "50%", "background": dot_color,
            "marginRight": "6px", "verticalAlign": "middle",
        }),
        html.Span(label, style={"fontSize": "11px", "color": "#334155", "fontWeight": "600"}),
    ], style={"padding": "6px 10px", "borderRadius": "10px",
              "background": "#F8FBFF", "border": "1px solid #E2E8F0"})