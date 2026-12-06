from __future__ import annotations

import dash
from dash import Input, Output, State, html, dcc, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_components import kpi_card
from trustgrid.tg_db import (
    invalidate_uc_cache,
    uc_catalogs,
    uc_columns,
    uc_schemas,
    uc_table_details,
    uc_tables,
    uc_table_layer,
    uc_table_tags,
    uc_column_tags,
)
from trustgrid.services.platform_summary_service import (
    get_automation_center_snapshot,
    get_control_tower_snapshot,
    get_explorer_snapshot,
    get_investigation_case_detail,
    get_rule_studio_snapshot,
    list_investigation_cases,
)
from trustgrid.services.runtime_secret_service import resolve_runtime_value
from trustgrid.services.ai_task_service import execute_task
from trustgrid.services.rule_studio_service import (
    list_rule_pack_recommendations,
    persist_rule_pack_recommendations,
    promote_rule_pack_recommendations_by_id,
    recommendation_detail,
)


def _empty_table_columns(rows: list[dict]):
    if not rows:
        return []
    return [{'name': k.replace('_', ' ').title(), 'id': k} for k in rows[0].keys()]


# ── Chart helpers ────────────────────────────────────────────────────────

_CHART_LAYOUT = dict(
    margin=dict(l=28, r=24, t=10, b=32),
    plot_bgcolor='#ffffff',
    paper_bgcolor='rgba(0,0,0,0)',
    font=dict(family='Inter, Segoe UI, sans-serif', size=12, color='#334155'),
    xaxis=dict(showgrid=False, zeroline=False, showline=False),
    yaxis=dict(showgrid=True, gridcolor='rgba(148,163,184,0.16)', zeroline=False),
    showlegend=False,
    hovermode='x unified',
)


def _blank_figure(message: str = '') -> dict:
    return {
        'data': [],
        'layout': {
            **_CHART_LAYOUT,
            'annotations': [{
                'text': message or 'No data yet.',
                'xref': 'paper', 'yref': 'paper',
                'x': 0.5, 'y': 0.5, 'showarrow': False,
                'font': {'size': 13, 'color': '#94A3B8'},
            }],
        },
    }


def _build_passrate_figure(token: str, warehouse_id: str) -> dict:
    try:
        from trustgrid.tg_execution import trend_frames
        metrics, _runs, _results = trend_frames(token, warehouse_id=warehouse_id)
    except Exception:
        return _blank_figure('Pass-rate data unavailable.')
    if metrics is None or getattr(metrics, 'empty', True):
        return _blank_figure('No pass-rate history yet — run a rule first.')
    try:
        df = metrics.copy()
        if 'metric_date' not in df.columns or 'pass_rate' not in df.columns:
            return _blank_figure('Metric schema missing pass_rate / metric_date.')
        daily = df.groupby('metric_date', as_index=False)['pass_rate'].mean()
        daily = daily.sort_values('metric_date').tail(14)
        return {
            'data': [{
                'type': 'scatter', 'mode': 'lines+markers',
                'x': daily['metric_date'].astype(str).tolist(),
                'y': [float(v) for v in daily['pass_rate'].tolist()],
                'line': {'color': '#4F46E5', 'width': 2.5},
                'marker': {'size': 7, 'color': '#4F46E5'},
                'fill': 'tozeroy',
                'fillcolor': 'rgba(79,70,229,0.08)',
                'name': 'pass_rate',
            }],
            'layout': {**_CHART_LAYOUT, 'yaxis': {**_CHART_LAYOUT['yaxis'], 'tickformat': '.0%' if daily['pass_rate'].max() <= 1 else ''}},
        }
    except Exception:
        return _blank_figure('Failed to render pass-rate chart.')


def _build_severity_figure(snap: dict) -> dict:
    rows = snap.get('incidents_by_table') or []
    if not rows:
        return _blank_figure('No incidents in current window.')
    try:
        tops = sorted(rows, key=lambda r: int(r.get('incident_count', 0) or 0), reverse=True)[:8]
        labels = [str(r.get('table_fqn', '?')).split('.')[-1][:24] for r in tops]
        critical = [int(r.get('critical_count', 0) or 0) for r in tops]
        total = [int(r.get('incident_count', 0) or 0) for r in tops]
        non_crit = [max(t - c, 0) for t, c in zip(total, critical)]
        return {
            'data': [
                {'type': 'bar', 'x': labels, 'y': critical, 'name': 'Critical',
                 'marker': {'color': '#DC2626'}},
                {'type': 'bar', 'x': labels, 'y': non_crit, 'name': 'Other',
                 'marker': {'color': '#F59E0B'}},
            ],
            'layout': {**_CHART_LAYOUT, 'barmode': 'stack', 'showlegend': True,
                       'legend': {'orientation': 'h', 'y': 1.08, 'x': 0}},
        }
    except Exception:
        return _blank_figure('Failed to render severity chart.')


def _resolved_token(token: str | None) -> str:
    return (resolve_runtime_value(token or "") or "").strip()


def _build_ai_task_kwargs(token, ai_provider, ai_mode, ai_endpoint, ai_gw_url, ai_gw_model):
    """Build AI task kwargs using the unified AI config resolver."""
    from trustgrid.services.runtime_context import resolve_ai_call_config
    cfg = resolve_ai_call_config(
        session_token=token,
        session_ai_provider=ai_provider,
        session_ai_databricks_mode=ai_mode,
        session_ai_serving_endpoint=ai_endpoint,
        session_ai_gateway_url=ai_gw_url,
        session_ai_gateway_model=ai_gw_model,
    )
    return {
        'ai_provider': cfg.provider,
        'ai_endpoint': cfg.endpoint,
        'ai_gateway_url': cfg.gateway_url,
        'ai_mode': cfg.databricks_mode,
        'provider': cfg.provider,
    }


def _default_explorer_detail():
    return html.Div([
        html.Div('No dataset selected yet.', className='card-title-sm'),
        html.Div(
            'Search or browse the entity list, then select a table to inspect its quality context and actions.',
            className='card-copy',
        ),
    ])


def _rule_studio_table_context(selected_table: str) -> str:
    if not selected_table:
        return 'Dataset context will appear here after you select a table in Explorer.'
    parts = [p for p in str(selected_table).split('.') if p]
    if len(parts) == 3:
        catalog, schema, table = parts
        return f'Catalog: {catalog} • Schema: {schema} • Table: {table}'
    return f'Dataset context: {selected_table}'


def _rule_studio_layer_badge(layer: str):
    normalized = str(layer or 'unclassified').strip().lower() or 'unclassified'
    color = {'bronze': 'secondary', 'silver': 'info', 'gold': 'warning'}.get(normalized, 'light')
    return dbc.Badge(f'Layer: {normalized.title()}', color=color, text_color='dark' if color in ('warning', 'light') else 'white', className='px-3 py-2')


def _rule_studio_schema_summary(profile: dict | None):
    profile = profile or {}
    columns = profile.get('columns', []) or []
    if not columns:
        return html.Div('Schema metadata will appear here after a dataset is selected.', className='card-copy')
    names = [str(c.get('name') or c.get('column_name') or '') for c in columns if str(c.get('name') or c.get('column_name') or '').strip()]
    preview = ', '.join(names[:8]) + (', ...' if len(names) > 8 else '')
    return html.Div([html.Div(f'Columns profiled: {len(names)}', className='mb-1'), html.Div(preview or 'Column metadata unavailable.', className='card-copy')])


def _rule_studio_rec_detail(rows: list[dict], selected_rows: list[int] | None):
    if not rows:
        return 'No Rule Studio recommendations are queued for the selected dataset yet.'
    if not selected_rows:
        return 'Select a recommendation row to inspect its rationale, applicability, and promotion payload.'
    idx = selected_rows[0]
    if idx >= len(rows):
        return 'Selected recommendation is no longer available. Refresh the queue and try again.'
    detail = recommendation_detail(rows[idx])
    applicability = detail.get('applicability') or {}
    parameters = detail.get('parameters') or {}
    applicability_text = ', '.join(f'{k}: {v}' for k, v in applicability.items()) if applicability else 'Not provided'
    parameter_text = ', '.join(f'{k}: {v}' for k, v in parameters.items()) if parameters else 'None'
    return html.Div([html.Div(detail.get('title') or 'Recommendation', className='card-title-sm mb-2'), html.Div(detail.get('summary') or 'No summary available.', className='mb-2'), html.Ul([html.Li(f"Pack: {detail.get('pack_name') or 'AI rule pack'}"), html.Li(f"Rule type: {detail.get('rule_type') or 'custom_sql'}"), html.Li(f"Column: {detail.get('column_name') or 'table-level'}"), html.Li(f"Priority: {detail.get('priority') or 'medium'} • Confidence: {float(detail.get('confidence_score') or 0.0):.2f}"), html.Li(f"Layer: {detail.get('layer') or 'unclassified'} • Domain: {detail.get('domain') or 'n/a'}"), html.Li(f"Applicability: {applicability_text}"), html.Li(f"Parameters: {parameter_text}"), html.Li(f"Source: {detail.get('source') or 'rule_studio_ai'}")], className='pro-list')])


def _render_explorer_detail(row: dict):
    table_fqn = row.get('table_fqn') or 'Table'
    layer = row.get('layer') or '—'
    coverage = row.get('coverage') or '—'
    open_incidents = row.get('open_incidents') or 0
    recommendations = row.get('recommendations') or 0
    last_run = row.get('last_run') or '—'
    source = row.get('source') or '—'
    columns = row.get('columns') or []
    table_tags = row.get('table_tags') or {}
    column_tags = row.get('column_tags') or {}

    tag_badges = [
        dbc.Badge(f"{k}: {v}", color="info", outline=True, className="me-1 mb-1")
        for k, v in table_tags.items()
    ]

    def _col_tag_str(col_name):
        tags = column_tags.get(col_name, [])
        if not tags: return ""
        return " [" + ", ".join(f"{t.get('tag_name')}={t.get('tag_value')}" for t in tags) + "]"

    column_preview = html.Ul([
        html.Li([
            html.Span(f"{c.get('name')} ({c.get('type')})"),
            html.Small(_col_tag_str(c.get('name')), className='text-muted ms-1')
        ]) for c in columns[:12]
    ], className='pro-list') if columns else html.Div('Column metadata not loaded yet.', className='card-copy')

    return html.Div([
        html.H5(table_fqn),
        html.Div(tag_badges, className="mb-2") if tag_badges else None,
        html.Div(f'Layer: {layer}', className='card-copy'),
        html.Div(f'Coverage: {coverage}', className='card-copy'),
        html.Div(f'Source: {source}', className='card-copy'),
        html.Div(f'Open incidents: {open_incidents}', className='card-copy'),
        html.Div(f'Recommendations: {recommendations}', className='card-copy'),
        html.Div(f'Last run: {last_run}', className='card-copy'),
        html.Hr(),
        html.Div('Column preview', className='card-title-sm mb-2'),
        column_preview,
        html.Hr(),
        html.Div('What to do next', className='card-title-sm mb-2'),
        html.Div([
            dcc.Link(
                html.Div([
                    html.Div('Open Rule Studio', className='quick-action-title'),
                    html.Div('Create or refine reusable rules for this dataset.', className='quick-action-copy'),
                ], className='quick-action-card'),
                href='/rule-studio',
            ),
            dcc.Link(
                html.Div([
                    html.Div('Run checks', className='quick-action-title'),
                    html.Div('Execute validations for this dataset now.', className='quick-action-copy'),
                ], className='quick-action-card'),
                href='/run-rules',
            ),
            dcc.Link(
                html.Div([
                    html.Div('Investigate issues', className='quick-action-title'),
                    html.Div('Open failures, trends, and root-cause workflows.', className='quick-action-copy'),
                ], className='quick-action-card'),
                href='/investigations',
            ),
            dcc.Link(
                html.Div([
                    html.Div('View in Control Tower', className='quick-action-title'),
                    html.Div('Review incidents, drift, and recommendations.', className='quick-action-copy'),
                ], className='quick-action-card'),
                href='/control-tower',
            ),
        ], className='quick-action-grid mt-2'),
        html.Hr(),
        html.Div('Unity Catalog DQ Sync', className='card-title-sm mb-2'),
        html.Div('Persist platform health status back to Databricks tags.', className='card-copy mb-2'),
        dbc.Button('Sync Table Health to UC', id='explorer-sync-uc-btn', color='secondary', size='sm', outline=True),
        html.Div(id='explorer-sync-feedback', className='inline-feedback mt-1'),
    ])


def _filter_explorer_rows(rows: list[dict], search: str, layer: str) -> list[dict]:
    filtered = rows or []

    if layer:
        wanted = str(layer).strip().lower()
        filtered = [
            r for r in filtered
            if str(r.get('layer') or '').strip().lower() == wanted
        ]

    if search:
        needle = str(search).strip().lower()
        filtered = [
            r for r in filtered
            if needle in str(r.get('table_fqn') or '').lower()
            or needle in str(r.get('layer') or '').lower()
            or needle in str(r.get('coverage') or '').lower()
        ]

    return filtered

def _resolve_table_layer(fqn: str, token: str, warehouse_id: str = "") -> str:
    # 1. Try Unity Catalog tag
    uc_layer = uc_table_layer(fqn, token, warehouse_id)
    if uc_layer:
        return uc_layer

    # 2. Fallback (name-based)
    name = str(fqn or "").lower()
    if "bronze" in name:
        return "bronze"
    if "silver" in name:
        return "silver"
    if "gold" in name:
        return "gold"

    # 3. Default
    return "unclassified"

def _sync_explorer_rows_with_selection(rows: list[dict], search_text: str, picker_fqn: str,token: str,warehouse_id: str) -> tuple[list[dict], list[int]]:
    rows = list(rows or [])
    picker_fqn = str(picker_fqn or '').strip()
    needle = str(search_text or '').strip().lower()

    # If a live UC table is selected but not present in the platform snapshot,
    # inject it so the entity grid and detail panel stay connected.
    if picker_fqn:
        existing_idx = next(
            (idx for idx, row in enumerate(rows)
             if str(row.get('table_fqn') or '').strip().lower() == picker_fqn.lower()),
            None,
        )
        if existing_idx is None:
            rows.insert(0, {
                'table_fqn': picker_fqn,
                'layer': _resolve_table_layer(picker_fqn, token, warehouse_id),
                'coverage': 'discovered_live',
                'source': 'unity_catalog_live',
                'open_incidents': 0,
                'recommendations': 0,
                'last_run': '—',
            })
            return rows, [0]
        return rows, [existing_idx]

    if not needle:
        return rows, []

    # Exact FQN match
    exact_fqn = [
        idx for idx, row in enumerate(rows)
        if str(row.get('table_fqn') or '').strip().lower() == needle
    ]
    if exact_fqn:
        return rows, [exact_fqn[0]]

    # Exact table-name match on final segment only
    exact_table = [
        idx for idx, row in enumerate(rows)
        if str(row.get('table_fqn') or '').strip().split('.')[-1].lower() == needle
    ]
    if len(exact_table) == 1:
        return rows, [exact_table[0]]

    # Unique partial match
    partial = [
        idx for idx, row in enumerate(rows)
        if needle in str(row.get('table_fqn') or '').strip().lower()
    ]
    if len(partial) == 1:
        return rows, [partial[0]]

    return rows, []

def register_callbacks(app):
    @app.callback(
        Output('ct-kpi-incidents', 'children'),
        Output('ct-kpi-recommendations', 'children'),
        Output('ct-kpi-drift', 'children'),
        Output('ct-kpi-mode', 'children'),
        Output('ct-next-actions-panel', 'children'),
        Output('ct-incidents-grid', 'data'),
        Output('ct-recommendations-grid', 'data'),
        Output('ct-health-grid', 'data'),
        Output('ct-passrate-chart', 'figure'),
        Output('ct-severity-chart', 'figure'),
        Input('url', 'pathname'),
        Input('ct-refresh-btn', 'n_clicks'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State("session-ai-databricks-mode", "data"),
        prevent_initial_call=False,
    )
    def refresh_control_tower(pathname, _n, token, warehouse_id, ai_mode):
        if not pathname or pathname not in ('/', '/control-tower'):
            return (no_update,) * 10
        resolved_token = _resolved_token(token)
        empty_fig = _blank_figure('Configure token & warehouse in Settings to load charts.')
        if not resolved_token:
            empty = html.Div('Provide runtime configuration in Settings to load live control tower data.', className='card-copy')
            return (
                kpi_card('Open incidents', '—', '🚨', 'danger'),
                kpi_card('Open recommendations', '—', '🧠', 'primary'),
                kpi_card('Drift watch', '—', '📈', 'warning'),
                kpi_card('Automation mode', 'Recommend', '🤖', 'secondary'),
                empty,
                [], [], [],
                empty_fig, empty_fig,
            )
        snap = get_control_tower_snapshot(resolved_token, warehouse_id or '', mode=(ai_mode or 'recommend'))
        kpis = snap.get('kpis', {})

        # Anomaly detection — z-score scan over 14-day metrics
        anomaly_items: list = []
        anomaly_count = 0
        try:
            from trustgrid.services.anomaly_service import detect_anomalies
            anomalies = detect_anomalies(resolved_token, warehouse_id or '', lookback_days=14, z_threshold=2.5)
            anomaly_count = len(anomalies)
            for anom in anomalies[:3]:
                sev = anom.get('severity', 'warning')
                color = 'danger' if sev == 'critical' else 'warning'
                anomaly_items.append(html.Div([
                    dbc.Badge(f"ANOMALY · {sev.upper()}", color=color, className='me-2'),
                    html.Code(anom.get('table_fqn', '')),
                    html.Span(f" — {anom.get('message', '')}", className='text-muted ms-1'),
                ], className='card-copy mb-1'))
        except Exception as _anom_exc:
            anomaly_items = []

        base_actions = [html.Div(f'• {item}', className='card-copy') for item in (snap.get('recommended_actions') or ['No recommended actions.'])]
        actions_children = anomaly_items + ([html.Hr()] if anomaly_items else []) + base_actions

        drift_value = kpis.get('drift_watch', 0)
        drift_display = f"{drift_value} / {anomaly_count}Δ" if anomaly_count else drift_value

        return (
            kpi_card('Open incidents', kpis.get('open_incidents', 0), '🚨', 'danger'),
            kpi_card('Open recommendations', kpis.get('open_recommendations', 0), '🧠', 'primary'),
            kpi_card('Drift watch', drift_display, '📈', 'warning'),
            kpi_card('Automation mode', str(kpis.get('mode', 'recommend')).title(), '🤖', 'secondary'),
            actions_children,
            snap.get('incidents_by_table', []),
            snap.get('recommendations', []),
            snap.get('subsystem_health', []),
            _build_passrate_figure(resolved_token, warehouse_id or ''),
            _build_severity_figure(snap),
        )

    @app.callback(
        Output('explorer-catalog-dropdown', 'options'),
        Output('explorer-catalog-dropdown', 'value', allow_duplicate=True),
        Output('explorer-schema-dropdown', 'options'),
        Output('explorer-schema-dropdown', 'value', allow_duplicate=True),
        Output('explorer-table-dropdown', 'options'),
        Output('explorer-table-dropdown', 'value', allow_duplicate=True),
        Output('explorer-uc-status', 'children', allow_duplicate=True),
        Output('explorer-detail-panel', 'children', allow_duplicate=True),
        Input('url', 'pathname'),
        Input('catalog-tabs', 'active_tab'),
        Input('catalog-content-ready', 'data'),
        Input('explorer-refresh-btn', 'n_clicks'),
        Input('explorer-catalog-dropdown', 'value'),
        Input('explorer-schema-dropdown', 'value'),
        Input('explorer-table-dropdown', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call="initial_duplicate",
    )
    def load_uc_picker(pathname, catalog_tab, catalog_ready, _refresh, catalog, schema, table, token, warehouse_id):
        if pathname == '/explorer':
            pass
        elif catalog_ready == 'tab-explorer':
            pass  # catalog just rendered explorer tab — guaranteed DOM-ready
        elif pathname == '/catalog' and catalog_tab == 'tab-explorer':
            pass
        else:
            return (no_update,) * 8

        resolved_token = _resolved_token(token)
        if not resolved_token:
            return (
                [],
                None,
                [],
                None,
                [],
                None,
                'Provide runtime configuration in Settings to browse Unity Catalog.',
                _default_explorer_detail(),
            )

        trigger = dash.callback_context.triggered_id
        if trigger == 'explorer-refresh-btn':
            invalidate_uc_cache()

        catalogs = uc_catalogs(resolved_token, warehouse_id or '') or []
        catalog_options = [{'label': item, 'value': item} for item in catalogs]

        if catalog not in catalogs:
            catalog = catalogs[0] if catalogs else None

        schemas = uc_schemas(catalog, resolved_token, warehouse_id or '') if catalog else []
        schema_options = [{'label': item, 'value': item} for item in schemas]

        if schema not in schemas:
            schema = schemas[0] if schemas else None

        tables = uc_tables(catalog, schema, resolved_token, warehouse_id or '') if catalog and schema else []
        table_options = [{'label': item, 'value': item} for item in tables]

        if table not in tables:
            table = tables[0] if tables else None

        detail_panel = _default_explorer_detail()
        status = 'Unity Catalog discovery is ready.'

        if catalog and schema and table:
            fqn = f"{catalog}.{schema}.{table}"
            detail = uc_table_details(fqn, resolved_token) or {}
            table_tags = uc_table_tags(fqn, resolved_token, warehouse_id or '')
            column_tags = uc_column_tags(fqn, resolved_token, warehouse_id or '')
            detail_panel = _render_explorer_detail({
                'table_fqn': fqn,
                'layer': _resolve_table_layer(fqn, resolved_token, warehouse_id or ''),
                'coverage': 'discovered_live',
                'source': 'unity_catalog_live',
                'open_incidents': 0,
                'recommendations': 0,
                'last_run': '—',
                'columns': detail.get('columns', []),
                'table_tags': table_tags,
                'column_tags': column_tags,
            })
            status = f'Loaded {len(detail.get("columns", []))} columns from {fqn}.'

        return (
            catalog_options,
            catalog,
            schema_options,
            schema,
            table_options,
            table,
            status,
            detail_panel,
        )
    @app.callback(
        Output('explorer-catalog-dropdown', 'value', allow_duplicate=True),
        Output('explorer-schema-dropdown', 'value', allow_duplicate=True),
        Output('explorer-table-dropdown', 'value', allow_duplicate=True),
        Output('explorer-uc-status', 'children', allow_duplicate=True),
        Input('explorer-search-btn', 'n_clicks'),
        Input('explorer-search', 'n_submit'),
        State('explorer-search', 'value'),
        State('url', 'pathname'),
        State('catalog-tabs', 'active_tab'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call="initial_duplicate",
    )
    def sync_typed_fqn_to_uc_picker(search_clicks, search_submit, search_value, pathname, catalog_tab, token, warehouse_id):
        if pathname not in ('/explorer',) and not (pathname == '/catalog' and catalog_tab == 'tab-explorer'):
            return no_update, no_update, no_update, no_update

        trigger = dash.callback_context.triggered_id
        if trigger not in ('explorer-search-btn', 'explorer-search'):
            return no_update, no_update, no_update, no_update

        typed = str(search_value or '').strip()
        if typed.count('.') != 2:
            return no_update, no_update, no_update, no_update

        catalog, schema, table = [part.strip() for part in typed.split('.', 2)]
        if not catalog or not schema or not table:
            return no_update, no_update, no_update, no_update

        resolved_token = _resolved_token(token)
        if not resolved_token:
            return no_update, no_update, no_update, no_update

        catalogs = uc_catalogs(resolved_token, warehouse_id or '') or []
        if catalog not in catalogs:
            return no_update, no_update, no_update, f'Typed table {typed} was not found in live Unity Catalog.'

        schemas = uc_schemas(catalog, resolved_token, warehouse_id or '') if catalog else []
        if schema not in schemas:
            return no_update, no_update, no_update, f'Typed table {typed} was not found in live Unity Catalog.'

        tables = uc_tables(catalog, schema, resolved_token, warehouse_id or '') if catalog and schema else []
        if table not in tables:
            return no_update, no_update, no_update, f'Typed table {typed} was not found in live Unity Catalog.'

        return catalog, schema, table, f'Live Unity Catalog synced to {typed}.'

    @app.callback(
        Output('explorer-grid', 'data'),
        Output('explorer-grid', 'selected_rows'),
        Output('explorer-search', 'value'),
        Input('url', 'pathname'),
        Input('catalog-tabs', 'active_tab'),
        Input('catalog-content-ready', 'data'),
        Input('explorer-search-btn', 'n_clicks'),
        Input('explorer-search', 'n_submit'),
        Input('explorer-clear-btn', 'n_clicks'),
        Input('explorer-refresh-btn', 'n_clicks'),
        Input('explorer-layer', 'value'),
        Input('explorer-catalog-dropdown', 'value'),
        Input('explorer-schema-dropdown', 'value'),
        Input('explorer-table-dropdown', 'value'),
        State('explorer-search', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def load_explorer_grid(
        pathname,
        catalog_tab,
        catalog_ready,
        search_clicks,
        search_submit,
        clear_clicks,
        refresh_clicks,
        layer,
        catalog,
        schema,
        table,
        search,
        token,
        warehouse_id,
    ):
        if pathname == '/explorer':
            pass
        elif catalog_ready == 'tab-explorer':
            pass  # catalog just rendered explorer tab — guaranteed DOM-ready
        elif pathname == '/catalog' and catalog_tab == 'tab-explorer':
            pass
        else:
            return no_update, no_update, no_update

        resolved_token = _resolved_token(token)
        if not resolved_token:
            return [], [], ''

        trigger = dash.callback_context.triggered_id
        picker_fqn = f"{catalog}.{schema}.{table}" if catalog and schema and table else ''

        effective_search = (search or '').strip()
        effective_layer = (layer or '').strip()

        if trigger == 'explorer-clear-btn':
            effective_search = ''
        elif trigger in ('explorer-search-btn', 'explorer-search'):
            effective_search = (search or '').strip()
        elif trigger in ('explorer-catalog-dropdown', 'explorer-schema-dropdown', 'explorer-table-dropdown'):
            if picker_fqn:
                effective_search = picker_fqn
        elif trigger in (None, 'url'):
            effective_search = (search or '').strip()

        rows = get_explorer_snapshot(
            resolved_token,
            warehouse_id or '',
            search='',
            layer='',
        ) or []

        filtered_rows = _filter_explorer_rows(rows, effective_search, effective_layer)

        synced_rows, selected_rows = _sync_explorer_rows_with_selection(
            filtered_rows,
            effective_search,
            picker_fqn,
            resolved_token,
            warehouse_id or '',
        )

        return synced_rows, selected_rows, effective_search

    @app.callback(
        Output('explorer-detail-panel', 'children', allow_duplicate=True),
        Output('session-selected-table', 'data', allow_duplicate=True),
        Input('explorer-grid', 'selected_rows'),
        State('explorer-grid', 'data'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def load_explorer_detail(selected_rows, grid_data, token, warehouse_id):
        if not selected_rows or not grid_data:
            return _default_explorer_detail(), no_update
        idx = selected_rows[0]
        if idx >= len(grid_data):
            return _default_explorer_detail(), no_update
        row = dict(grid_data[idx])
        table_fqn = str(row.get('table_fqn') or '').strip()
        resolved_token = _resolved_token(token)
        if resolved_token and table_fqn.count('.') == 2:
            detail = uc_table_details(table_fqn, resolved_token) or {}
            row['columns'] = detail.get('columns', [])
            row['table_tags'] = uc_table_tags(table_fqn, resolved_token, warehouse_id or '')
            row['column_tags'] = uc_column_tags(table_fqn, resolved_token, warehouse_id or '')
        return _render_explorer_detail(row), table_fqn


    @app.callback(
        Output('session-selected-table', 'data', allow_duplicate=True),
        Input('explorer-catalog-dropdown', 'value'),
        Input('explorer-schema-dropdown', 'value'),
        Input('explorer-table-dropdown', 'value'),
        State('url', 'pathname'),
        State('catalog-tabs', 'active_tab'),
        prevent_initial_call=True,
    )
    def sync_picker_selected_table(catalog, schema, table, pathname, catalog_tab):
        on_explorer = pathname == '/explorer' or (pathname == '/catalog' and catalog_tab == 'tab-explorer')
        if not on_explorer or not (catalog and schema and table):
            return no_update
        return f"{catalog}.{schema}.{table}"

    @app.callback(
        Output('investigation-case-picker', 'options'),
        Output('investigation-case-meta', 'data'),
        Output('investigation-ai-summary', 'children'),
        Output('investigation-evidence-grid', 'data'),
        Output('investigation-evidence-grid', 'columns'),
        Output('investigation-timeline-grid', 'data'),
        Output('investigation-timeline-grid', 'columns'),
        Output('investigation-lineage-panel', 'children'),
        Output('investigation-actions-panel', 'children'),
        Input('url', 'pathname'),
        Input('investigation-case-picker', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State('session-ai-provider', 'data'),
        State('session-ai-databricks-mode', 'data'),
        State('session-ai-serving-endpoint', 'data'),
        State('session-ai-gateway-url', 'data'),
        State('session-ai-gateway-model', 'data'),
        prevent_initial_call=False,
    )
    def load_investigation(pathname, case_value, token, warehouse_id,
                           ai_provider, ai_mode, ai_endpoint, ai_gw_url, ai_gw_model):
        if not pathname or pathname != '/investigations':
            return (no_update,) * 9
        resolved_token = _resolved_token(token)
        if not resolved_token:
            return [], {}, 'Provide runtime configuration in Settings to investigate live failures.', [], [], [], [], 'Lineage context unavailable.', 'Actions unavailable.'
        cases = list_investigation_cases(resolved_token, warehouse_id or '', limit=100)
        options = [{'label': f"[{c.get('case_type')}] {c.get('table_fqn') or ''} — {c.get('rule_name') or c.get('label')}", 'value': f"{c.get('case_type')}::{c.get('case_id')}"} for c in cases]
        if not case_value and options:
            case_value = options[0]['value']
        if not case_value:
            return options, {}, 'No open investigations available.', [], [], [], [], 'No lineage context.', 'No actions.'
        case_type, case_id = case_value.split('::', 1)
        detail = get_investigation_case_detail(case_id, case_type, resolved_token, warehouse_id or '')
        evidence = detail.get('evidence', [])
        timeline = detail.get('timeline', [])
        lineage = detail.get('lineage', [])

        # ── AI-generated summary ──────────────────────────────────────────
        ai_summary_text = detail.get('ai_summary', '')
        if not ai_summary_text or ai_summary_text == 'No summary available.':
            try:
                from trustgrid.services.runtime_context import resolve_ai_call_config
                ai_cfg = resolve_ai_call_config(
                    session_token=token,
                    session_ai_provider=ai_provider,
                    session_ai_databricks_mode=ai_mode,
                    session_ai_serving_endpoint=ai_endpoint,
                    session_ai_gateway_url=ai_gw_url,
                    session_ai_gateway_model=ai_gw_model,
                )
                task_result = execute_task(
                    'summarize_incident_cluster',
                    token=resolved_token,
                    warehouse_id=warehouse_id or '',
                    related_entity_type=case_type,
                    related_entity_key=case_id,
                    evidence=evidence[:10],
                    timeline=timeline[:10],
                    lineage=lineage[:5] if isinstance(lineage, list) else [],
                    ai_provider=ai_cfg.provider,
                    ai_endpoint=ai_cfg.endpoint,
                    ai_gateway_url=ai_cfg.gateway_url,
                    ai_mode=ai_cfg.databricks_mode,
                    provider=ai_cfg.provider,
                )
                if task_result.ok and isinstance(task_result.parsed, dict):
                    ai_summary_text = str(task_result.parsed.get('summary', '')) or str(task_result.raw_text or '')[:500]
                elif task_result.raw_text:
                    ai_summary_text = str(task_result.raw_text)[:500]
                else:
                    ai_summary_text = 'AI summary generation did not return structured output.'
            except Exception as exc:
                ai_summary_text = f'AI summary unavailable: {exc}'

        ai_summary_panel = html.Div([
            html.Div('AI Investigation Summary', className='card-title-sm mb-2'),
            html.P(ai_summary_text, className='card-copy'),
        ])

        # ── Dynamic actions ───────────────────────────────────────────────
        action_items = [
            html.Li('Review the evidence payload and failure signature.'),
            html.Li('Correlate with lineage or upstream changes before escalating.'),
        ]
        if evidence:
            action_items.append(html.Li(f'{len(evidence)} evidence row(s) found — inspect for patterns or recurring columns.'))
        if timeline:
            action_items.append(html.Li(f'{len(timeline)} timeline event(s) — check for recurrence patterns.'))
        action_items.append(html.Li('Open or update a recommendation / incident if the issue persists.'))

        drill_links: list = []
        case_table_fqn_for_drill = str(detail.get('table_fqn') or '')
        if case_table_fqn_for_drill:
            drill_links.append(dcc.Link(
                '🔍 Inspect failed rows for this table →',
                href='/failed-records',
                className='me-3',
                style={'color': '#4F46E5', 'fontWeight': '600'},
            ))
            drill_links.append(dcc.Link(
                '📈 Trend analysis →',
                href='/trends',
                style={'color': '#4F46E5', 'fontWeight': '600'},
            ))

        actions = html.Div([
            html.Ul(action_items, className='pro-list'),
            html.Div(drill_links, className='mt-2') if drill_links else None,
        ])

        # ── Lineage panel + RCA chain ─────────────────────────────────────
        lineage_children: list = []
        if isinstance(lineage, list) and lineage:
            lineage_children.extend([
                html.Div('Upstream/downstream context', className='card-title-sm mb-2'),
                html.Ul([html.Li(str(item), className='card-copy') for item in lineage[:10]], className='pro-list'),
            ])
        else:
            lineage_children.append(html.Div('No lineage context available for this case.', className='card-copy'))

        # RCA trace when the case resolves to a concrete table_fqn
        case_table_fqn = str(detail.get('table_fqn') or '')
        if case_table_fqn:
            try:
                from trustgrid.services.rca_service import trace_rca
                rca = trace_rca(case_table_fqn, resolved_token, warehouse_id or '', max_depth=4, lookback_days=7)
                chain = rca.get('rca_chain', []) or []
                suspected = rca.get('suspected_origins', []) or []
                diagnosis = rca.get('diagnosis', '')
                if chain:
                    chain_rows = []
                    for node in chain[:12]:
                        status = node.get('failure_status', 'unknown')
                        badge_color = {'failing': 'danger', 'passing': 'success'}.get(status, 'secondary')
                        origin_tag = ' 🎯 suspected origin' if node.get('is_suspected_origin') else ''
                        chain_rows.append(html.Li([
                            dbc.Badge(status.upper(), color=badge_color, className='me-2'),
                            html.Span(f"depth {node.get('depth', 0)} · ", className='text-muted'),
                            html.Code(node.get('table_fqn', '')),
                            html.Span(origin_tag, className='text-warning ms-2'),
                        ], className='card-copy mb-1'))
                    lineage_children.extend([
                        html.Hr(),
                        html.Div('RCA chain (upstream failure propagation)', className='card-title-sm mb-2'),
                        html.Div(diagnosis, className='card-copy mb-2') if diagnosis else None,
                        html.Ul(chain_rows, className='pro-list'),
                        html.Div(
                            [html.Strong('Suspected origin(s): '), html.Code(', '.join(suspected))],
                            className='card-copy mt-2',
                        ) if suspected else None,
                    ])
            except Exception as _rca_exc:
                lineage_children.append(html.Div(f'RCA unavailable: {_rca_exc}',
                                                 className='card-copy text-muted'))

        lineage_panel = html.Div([c for c in lineage_children if c is not None])

        return options, {'case_type': case_type, 'case_id': case_id}, ai_summary_panel, evidence, _empty_table_columns(evidence), timeline, _empty_table_columns(timeline), lineage_panel, actions

    @app.callback(
        Output('investigation-evidence-detail', 'children'),
        Input('investigation-evidence-grid', 'selected_rows'),
        State('investigation-evidence-grid', 'data'),
        prevent_initial_call=True,
    )
    def show_evidence_detail(selected_rows, grid_data):
        if not selected_rows or not grid_data:
            return 'Select an evidence row to inspect full detail.'
        idx = selected_rows[0]
        if idx >= len(grid_data):
            return no_update
        row = grid_data[idx] or {}
        items = []
        for key, value in row.items():
            items.append(html.Div([
                html.Strong(f'{key}: ', style={'color': '#4338CA'}),
                html.Span(str(value) if value not in (None, '') else html.Em('—', style={'color': '#94A3B8'})),
            ], className='mb-1', style={'fontSize': '12px', 'wordBreak': 'break-word'}))
        return html.Div([
            html.Div('Selected failed record', className='card-title-sm mb-2'),
            html.Div(items),
        ])

    @app.callback(
        Output('rs-count-templates', 'children'),
        Output('rs-count-instances', 'children'),
        Output('rs-count-runs', 'children'),
        Output('rs-count-failures', 'children'),
        Output('rule-studio-rec-grid', 'data'),
        Output('rule-studio-ai-output', 'children'),
        Output('rule-studio-selected-table', 'children'),
        Output('rule-studio-table-context', 'children'),
        Output('rule-studio-layer-badge-wrap', 'children'),
        Output('rule-studio-schema-summary', 'children'),
        Output('rule-studio-plan-summary', 'children'),
        Output('rule-studio-plan-checks', 'children'),
        Output('rule-studio-rec-detail', 'children'),
        Input('url', 'pathname'),
        Input('catalog-tabs', 'active_tab'),
        Input('catalog-content-ready', 'data'),
        Input('rule-studio-run-ai', 'n_clicks'),
        Input('rule-studio-generate-plan', 'n_clicks'),
        Input('rule-studio-promote-pack', 'n_clicks'),
        State('rule-studio-command', 'value'),
        State('rule-studio-rec-grid', 'selected_rows'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State('session-selected-table', 'data'),
        State('session-ai-provider', 'data'),
        State('session-ai-serving-endpoint', 'data'),
        State('session-ai-gateway-url', 'data'),
        State('session-ai-databricks-mode', 'data'),
        State('session-ai-gateway-model', 'data'),
        prevent_initial_call=False,
    )
    def load_rule_studio(pathname, catalog_tab, catalog_ready, run_ai_clicks, generate_plan_clicks, promote_pack_clicks, command, rec_selected_rows, token, warehouse_id, selected_table, ai_provider, ai_serving_endpoint, ai_gateway_url, ai_databricks_mode, ai_gateway_model):
        if pathname == '/rule-studio':
            pass  # direct route
        elif catalog_ready == 'tab-studio':
            pass  # catalog just rendered rule studio tab — guaranteed DOM-ready
        elif pathname == '/catalog' and catalog_tab == 'tab-studio':
            pass  # catalog merged surface — rule studio tab active
        else:
            return (no_update,) * 13
        resolved_token = _resolved_token(token)
        selected_table = str(selected_table or '').strip()
        table_context = _rule_studio_table_context(selected_table)
        selected_profile = uc_table_details(selected_table, resolved_token) if selected_table and resolved_token else {}
        if selected_table:
            try:
                layer = _resolve_table_layer(selected_table, resolved_token, warehouse_id or '') if resolved_token else 'unclassified'
            except Exception:
                layer = 'unclassified'
            selected_table_label = f'Working dataset: {selected_table}'
        else:
            layer = 'unclassified'
            selected_table_label = 'Working dataset: choose one from Explorer to generate grounded QA recommendations.'
        layer_badge = _rule_studio_layer_badge(layer)
        schema_summary = _rule_studio_schema_summary(selected_profile)
        empty_plan_summary = 'Select a dataset in Explorer to generate a QA plan.'
        empty_plan_checks = html.Div('No QA plan generated yet.', className='card-copy')
        default_detail = 'Select a recommendation row to inspect its rationale, applicability, and promotion payload.'
        if not resolved_token:
            return (kpi_card('Templates', '—', '📚', 'primary'), kpi_card('Instances', '—', '🧩', 'secondary'), kpi_card('Runs', '—', '▶️', 'warning'), kpi_card('Failures', '—', '🔍', 'danger'), [], 'Provide runtime configuration in Settings to load the canonical rule studio.', selected_table_label, table_context, layer_badge, schema_summary, empty_plan_summary, empty_plan_checks, default_detail)
        counts = get_rule_studio_snapshot(resolved_token, warehouse_id or '', table_fqn=selected_table).get('counts', {})
        rec_rows = list_rule_pack_recommendations(token=resolved_token, warehouse_id=warehouse_id or '', table_fqn=selected_table, status='open', limit=100) if selected_table else []
        ai_output = 'Use Generate QA plan to inspect what the AI QA engineer recommends before running the structured AI task.'
        plan_summary = empty_plan_summary
        plan_checks = empty_plan_checks
        recommended_checks = ['Freshness and arrival checks', 'Schema drift detection', 'Null spike detection on required fields', 'Duplicate raw-record detection'] if layer == 'bronze' else ['Primary key uniqueness', 'Join loss / explosion checks', 'Standardization and conformity checks', 'Referential integrity checks'] if layer == 'silver' else ['KPI drift checks', 'Aggregation reconciliation', 'Business threshold validation', 'Reporting completeness checks'] if layer == 'gold' else ['Schema profiling', 'Null ratio checks', 'Duplicate detection', 'Freshness checks']
        trigger = dash.callback_context.triggered_id
        if trigger == 'rule-studio-generate-plan':
            if not selected_table:
                plan_summary = 'No dataset selected. Start in Explorer and choose a table first.'
                plan_checks = html.Div('QA plan cannot be generated without a selected dataset.', className='card-copy')
            else:
                columns = (selected_profile or {}).get('columns', []) or []
                plan_summary = f'Recommended QA plan for {selected_table}. Layer: {str(layer).title()}. Columns profiled: {len(columns)}. Open recommendations in queue: {len(rec_rows)}.'
                plan_checks = html.Ul([html.Li(item, className='card-copy') for item in recommended_checks], className='pro-list')
                ai_output = 'QA plan generated. Review the proposed checks, then run the structured AI task to produce reusable recommendations.'
        elif trigger == 'rule-studio-run-ai':
            if not selected_table:
                ai_output = 'Select a dataset in Explorer first so the AI task can generate grounded QA recommendations.'
                plan_summary = 'No dataset selected.'
                plan_checks = html.Div('Run cannot proceed without a selected dataset.', className='card-copy')
            else:
                columns = (selected_profile or {}).get('columns', []) or []
                column_names = [c.get('name') for c in columns[:20] if c.get('name')]
                plan_summary = f'Running AI task for {selected_table}. Layer: {str(layer).title()}. Columns profiled: {len(columns)}.'
                plan_checks = html.Ul([html.Li(item, className='card-copy') for item in recommended_checks], className='pro-list')
                task = execute_task('propose_rule_pack', token=resolved_token, warehouse_id=warehouse_id or '', related_entity_type='table', related_entity_key=selected_table, table_fqn=selected_table, profile_summary=f"Layer: {layer}. Columns ({len(columns)} total): {column_names}", **_build_ai_task_kwargs(token, ai_provider, ai_databricks_mode, ai_serving_endpoint, ai_gateway_url, ai_gateway_model))
                if task.ok:
                    created = persist_rule_pack_recommendations(task.parsed, table_fqn=selected_table, token=resolved_token, warehouse_id=warehouse_id or '', layer=str(layer or ''))
                    templates = task.parsed.get('templates') if isinstance(task.parsed, dict) else []
                    pack_name = str((task.parsed or {}).get('rule_pack_name') or 'AI rule pack')
                    ai_output = html.Div([html.Div(f'AI task completed for {selected_table}.', className='mb-2'), html.Div(f'Pack: {pack_name} • Templates proposed: {len(templates) if isinstance(templates, list) else 0} • Recommendations queued: {len(created)}', className='mb-2'), html.Ul([html.Li(str(item.get('name') or item.get('rule_name') or 'Template')) for item in (templates or [])[:8]], className='pro-list') if templates else html.Div('No structured templates were returned by the AI task.', className='card-copy')]) if created else (task.raw_text if task.raw_text else 'AI task completed, but no structured recommendations were returned.')
                else:
                    ai_output = f"AI task failed for {selected_table}. Provider: {ai_provider or 'databricks'}. Error: {task.error}"
        elif trigger == 'rule-studio-promote-pack':
            if not selected_table:
                ai_output = 'Select a dataset in Explorer first so promotion can apply to a concrete table.'
            elif not rec_selected_rows:
                ai_output = 'Select one or more recommendations in the promotion queue before promoting them.'
            else:
                selected_ids = [rec_rows[idx].get('recommendation_id') for idx in rec_selected_rows if idx < len(rec_rows) and rec_rows[idx].get('recommendation_id')]
                promoted = promote_rule_pack_recommendations_by_id(selected_ids, token=resolved_token, warehouse_id=warehouse_id or '')
                ai_output = html.Div([html.Div(f'Promoted {len(promoted)} selected recommendations into reusable rule assets for {selected_table}.', className='mb-2'), html.Ul([html.Li(f"{item.get('title') or 'Rule'} • template {item.get('template_id')}") for item in promoted[:8]], className='pro-list')]) if promoted else 'No selected structured recommendations were eligible for promotion.'
        elif command:
            ai_output = f'Task draft: {command.strip()}'
        counts = get_rule_studio_snapshot(resolved_token, warehouse_id or '', table_fqn=selected_table).get('counts', {})
        rec_rows = list_rule_pack_recommendations(token=resolved_token, warehouse_id=warehouse_id or '', table_fqn=selected_table, status='open', limit=100) if selected_table else []
        return (kpi_card('Templates', counts.get('templates', 0), '📚', 'primary'), kpi_card('Instances', counts.get('instances', 0), '🧩', 'secondary'), kpi_card('Runs', counts.get('runs', 0), '▶️', 'warning'), kpi_card('Failures', counts.get('failures', 0), '🔍', 'danger'), rec_rows, ai_output, selected_table_label, table_context, layer_badge, schema_summary, plan_summary, plan_checks, _rule_studio_rec_detail(rec_rows, rec_selected_rows))

    @app.callback(
        Output('rule-studio-rec-detail', 'children', allow_duplicate=True),
        Input('rule-studio-rec-grid', 'selected_rows'),
        State('rule-studio-rec-grid', 'data'),
        prevent_initial_call=True,
    )
    def update_rec_detail_on_select(selected_rows, rec_data):
        return _rule_studio_rec_detail(rec_data or [], selected_rows)

    @app.callback(
        Output('explorer-sync-feedback', 'children'),
        Input('explorer-sync-uc-btn', 'n_clicks'),
        State('session-selected-table', 'data'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def sync_table_to_uc(n, table_fqn, token, wh_id):
        if not n or not table_fqn:
            return no_update
        from trustgrid.services.uc_sync_service import sync_table_health_to_uc
        res = sync_table_health_to_uc(table_fqn, _resolved_token(token), wh_id or '')
        if res.get('ok'):
            return dbc.Alert(f"Synced: {res.get('tag_value')}", color='success', className='py-1 px-2 mt-1 small')
        return dbc.Alert(f"Sync failed: {res.get('error')}", color='danger', className='py-1 px-2 mt-1 small')

    @app.callback(
        Output('ac-policy-summary', 'children'),
        Output('ac-decision-grid', 'data'),
        Output('ac-alert-grid', 'data'),
        Output('ac-health-grid', 'data'),
        Input('url', 'pathname'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State("session-ai-databricks-mode", "data"),
        prevent_initial_call=False,
    )
    def load_automation_center(pathname, token, warehouse_id, ai_transport_mode):
        if not pathname or pathname != '/automation-center':
            return (no_update,) * 4
        resolved_token = _resolved_token(token)
        if not resolved_token:
            return 'Provide runtime configuration in Settings to load automation policy state.', [], [], []
        snap = get_automation_center_snapshot(resolved_token, warehouse_id or '')
        return (
            f"AI transport mode: {(ai_transport_mode or 'serving_endpoint').replace('_', ' ').title()} • Operational autonomy policy is not yet configurable in the active shell.",
            snap.get('decision_rows', []),
            snap.get('alert_rows', []),
            snap.get('subsystem_health', []),
        )