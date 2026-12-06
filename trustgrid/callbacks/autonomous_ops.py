from __future__ import annotations

from dash import Input, Output, State, dash_table, html, no_update
import dash_bootstrap_components as dbc

from trustgrid.callbacks.common import *
from trustgrid.pages.shared import TABLE_STYLE


def _render_learning_table(rows: list[dict]) -> html.Div:
    if not rows:
        return empty_state('No learning signals yet', 'Run rules for a few days and the autonomy engine will start learning thresholds, drift, and noisy controls.')
    data = []
    for row in rows:
        data.append({
            'Table': row.get('table_fqn', ''),
            'Rule': row.get('rule_name', ''),
            'Type': row.get('rule_type', ''),
            'Latest fail rate': row.get('latest_failure_rate', 0),
            'Baseline fail rate': row.get('baseline_failure_rate', 0),
            'Drift': row.get('drift_score', 0),
            'Noise': row.get('noise_score', 0),
            'Recommended action': row.get('suggested_action', ''),
            'Rationale': row.get('rationale', ''),
        })
    return dash_table.DataTable(
        id='autonomy-learning-table',
        data=data,
        columns=[{'name': k, 'id': k} for k in data[0].keys()],
        page_size=8,
        style_table={'overflowX': 'auto'},
        **TABLE_STYLE,
    )


def _render_incidents_table(rows: list[dict]) -> html.Div:
    if not rows:
        return empty_state('No incidents open', 'Once persistent failures or anomalies are detected, the control tower will group them here.')
    data = []
    for row in rows:
        data.append({
            'Severity': row.get('severity', 'warning'),
            'Table': row.get('table_fqn', ''),
            'Rule': row.get('rule_name', ''),
            'Summary': row.get('summary', ''),
            'Owner': row.get('owner', ''),
            'Failures': row.get('failure_count', 0),
            'Jira': row.get('jira_key', ''),
            'Slack': row.get('slack_status', ''),
            'Status': row.get('status', ''),
        })
    return dash_table.DataTable(
        id='autonomy-incidents-table',
        data=data,
        columns=[{'name': k, 'id': k} for k in data[0].keys()],
        page_size=8,
        style_table={'overflowX': 'auto'},
        **TABLE_STYLE,
    )


def _render_watch_feed(anomalies: list[dict], stale_tables: list[dict]) -> html.Div:
    items = []
    for anomaly in anomalies[:4]:
        items.append(html.Div([
            html.Div('📉 Drift / anomaly', className='card-title-sm'),
            html.Div(str(anomaly.get('message') or anomaly.get('table_fqn') or ''), className='card-copy'),
        ], className='surface-subtle mb-2'))
    for stale in stale_tables[:4]:
        items.append(html.Div([
            html.Div('⏰ Freshness risk', className='card-title-sm'),
            html.Div(f"{stale.get('table_fqn', '')} — {stale.get('hours_since_refresh', '?')}h since refresh", className='card-copy'),
        ], className='surface-subtle mb-2'))
    if not items:
        return empty_state('No anomaly watch items', 'Autonomous monitoring will surface spikes and stale tables here.')
    return html.Div(items)


def _summary_panel(summary: dict, learning: list[dict], incidents: list[dict]) -> html.Div:
    bullets = [
        f"Learning recommendations: {summary.get('learning_items', 0)}",
        f"Anomalies detected: {summary.get('anomalies', 0)}",
        f"Stale tables: {summary.get('stale_tables', 0)}",
        f"Incidents touched: {summary.get('incidents', 0)}",
    ]
    if learning:
        first = learning[0]
        bullets.append(
            f"Highest-priority learning signal: {first.get('rule_name', 'rule')} on {first.get('table_fqn', 'table')} → {first.get('suggested_action', 'observe')}"
        )
    if incidents:
        top = incidents[0]
        bullets.append(
            f"Newest incident: {top.get('summary', '')} (owner: {top.get('owner', 'unassigned')})"
        )
    return html.Div([
        html.Div('Autonomy briefing', className='card-title-sm mb-2'),
        html.Ul([html.Li(item, className='card-copy') for item in bullets], className='metric-bullet'),
    ])


def register_callbacks(app):
    @app.callback(
        Output('autonomy-table-focus', 'options'),
        Input('url', 'pathname'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def load_autonomy_table_options(pathname, token, warehouse_id):
        if pathname != '/autonomous-ops':
            return []
        try:
            df = qry(f"SELECT DISTINCT table_name FROM {MONITOR_TABLE} WHERE is_monitored = true ORDER BY table_name", token or DB_TOKEN_ENV or '', warehouse_id or '', context='autonomy_table_options')
            if df is None or df.empty:
                return []
            return [{'label': str(v), 'value': str(v)} for v in df['table_name'].dropna().astype(str).tolist()]
        except Exception:
            return []

    @app.callback(
        Output('autonomy-kpi-open-wrap', 'children'),
        Output('autonomy-kpi-critical-wrap', 'children'),
        Output('autonomy-kpi-learning-wrap', 'children'),
        Output('autonomy-kpi-stale-wrap', 'children'),
        Output('autonomy-learning-table-wrap', 'children'),
        Output('autonomy-incidents-table-wrap', 'children'),
        Output('autonomy-watch-feed', 'children'),
        Output('autonomy-summary-panel', 'children'),
        Output('autonomy-inline-feedback', 'children'),
        Output('autonomy-last-run-store', 'data'),
        Input('url', 'pathname'),
        Input('autonomy-refresh-btn', 'n_clicks'),
        Input('autonomy-run-btn', 'n_clicks'),
        State('autonomy-mode', 'value'),
        State('autonomy-table-focus', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def load_autonomy_page(pathname, _refresh, n_run, mode, focus_table, token, warehouse_id):
        if pathname != '/autonomous-ops':
            return (no_update,) * 10
        t = token or DB_TOKEN_ENV or ''
        wid = warehouse_id or ''
        from trustgrid.services.autonomous_engine import build_autonomy_overview, run_autonomy_cycle

        auto_jira = mode in {'jira', 'jira_slack'}
        auto_slack = mode == 'jira_slack'
        feedback = ''
        last_run_payload = {}
        try:
            if n_run:
                last_run_payload = run_autonomy_cycle(t, wid, auto_jira=auto_jira, auto_slack=auto_slack)
                overview = {
                    'incident_stats': last_run_payload.get('incident_stats', {}),
                    'open_incidents': last_run_payload.get('open_incidents', []),
                    'learning_recommendations': last_run_payload.get('learning_recommendations', []),
                    'anomaly_preview': last_run_payload.get('anomalies', []),
                    'stale_preview': last_run_payload.get('stale_tables', []),
                }
                feedback = dbc.Alert(
                    f"Autonomy scan completed. Jira={'on' if auto_jira else 'off'}, Slack={'on' if auto_slack else 'off'}.",
                    color='success',
                    duration=3500,
                )
            else:
                overview = build_autonomy_overview(t, wid)
        except Exception as exc:
            return (
                kpi_card('Open incidents', '—', '🚨', 'danger'),
                kpi_card('Critical', '—', '🔥', 'warning'),
                kpi_card('Learning recs', '—', '🧠', 'primary'),
                kpi_card('Stale tables', '—', '⏰', 'secondary'),
                empty_state('Autonomy overview unavailable', str(exc)),
                empty_state('Autonomy overview unavailable', 'Check runtime credentials and monitoring tables.'),
                html.Div(),
                html.Div(),
                dbc.Alert(f'Autonomy scan failed: {exc}', color='danger'),
                {},
            )

        learning = overview.get('learning_recommendations') or []
        incidents = overview.get('open_incidents') or []
        anomalies = overview.get('anomaly_preview') or []
        stale_tables = overview.get('stale_preview') or []
        stats = overview.get('incident_stats') or {}

        if focus_table:
            learning = [row for row in learning if str(row.get('table_fqn') or '') == str(focus_table)]
            incidents = [row for row in incidents if str(row.get('table_fqn') or '') == str(focus_table)]
            anomalies = [row for row in anomalies if str(row.get('table_fqn') or '') == str(focus_table)]
            stale_tables = [row for row in stale_tables if str(row.get('table_fqn') or '') == str(focus_table)]

        open_card = kpi_card('Open incidents', stats.get('open_incidents', len(incidents)), '🚨', 'danger')
        critical_card = kpi_card('Critical', stats.get('critical_open', sum(1 for row in incidents if row.get('severity') == 'critical')), '🔥', 'warning')
        learning_card = kpi_card('Learning recs', len(learning), '🧠', 'primary')
        stale_card = kpi_card('Stale tables', len(stale_tables), '⏰', 'secondary')

        return (
            open_card,
            critical_card,
            learning_card,
            stale_card,
            _render_learning_table(learning),
            _render_incidents_table(incidents),
            _render_watch_feed(anomalies, stale_tables),
            _summary_panel(last_run_payload.get('summary', {'learning_items': len(learning), 'anomalies': len(anomalies), 'stale_tables': len(stale_tables), 'incidents': len(incidents)}), learning, incidents),
            feedback,
            last_run_payload,
        )
