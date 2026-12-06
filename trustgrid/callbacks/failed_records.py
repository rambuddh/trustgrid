"""
Callbacks for the Failed Records page.

This version fixes three structural issues from the legacy implementation:
1. selected-row state now stores the full record instead of a fragile row index,
2. rule filters are sourced from failed-record evidence instead of the base rules catalog,
3. action-bar / JIRA / acknowledgement flows operate on canonical failure context.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

import pandas as pd
from dash import Input, Output, State, callback_context, dcc, html, dash_table, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_components import empty_state, kpi_card
from trustgrid.tg_config import C, FAILED_RECORDS_TABLE
from trustgrid.tg_db import qry, safe_identifier, sql_quote


def _safe_text(value: str) -> str:
    return str(value or '').replace("'", "''")


def _date_default_window() -> tuple[str, str]:
    end = date.today()
    start = end - timedelta(days=14)
    return start.isoformat(), end.isoformat()


def _load_failed_records(
    table_fqn: str = '',
    rule_name: str = '',
    severity: str = '',
    date_from: str = '',
    date_to: str = '',
    token: str = '',
    warehouse_id: str = '',
    limit: int = 500,
) -> pd.DataFrame:
    wheres: list[str] = []
    if table_fqn:
        wheres.append(f"table_fqn = {sql_quote(table_fqn)}")
    if rule_name:
        wheres.append(f"rule_name = {sql_quote(rule_name)}")
    if severity:
        wheres.append(f"severity = {sql_quote(severity)}")
    if date_from:
        wheres.append(f"created_at >= {sql_quote(date_from)}")
    if date_to:
        wheres.append(f"created_at <= {sql_quote(date_to + ' 23:59:59')}")
    where_clause = f"WHERE {' AND '.join(wheres)}" if wheres else ''
    sql = f"""
        SELECT
            failure_id,
            table_fqn,
            column_name,
            COALESCE(rule_name, '') AS rule_name,
            COALESCE(severity, 'warning') AS severity,
            COALESCE(business_key, '') AS business_key,
            COALESCE(failed_row_json, failed_row_payload, '{{}}') AS failed_row_json,
            COALESCE(failure_reason, '') AS failure_reason,
            created_at,
            COALESCE(run_id, '') AS run_id,
            COALESCE(mapping_id, source_mapping_id, '') AS mapping_id,
            COALESCE(rule_id, source_rule_id, '') AS rule_id,
            COALESCE(known_issue, false) AS known_issue
        FROM {FAILED_RECORDS_TABLE}
        {where_clause}
        ORDER BY created_at DESC
        LIMIT {int(limit)}
    """
    try:
        df = qry(sql, token, warehouse_id, context='failed_records_load', raise_on_error=False)
        return df if df is not None else pd.DataFrame()
    except Exception:
        return pd.DataFrame()


def _distinct_failure_values(column: str, token: str, warehouse_id: str) -> list[dict]:
    col = safe_identifier(column)
    try:
        df = qry(
            f"SELECT DISTINCT {col} AS value FROM {FAILED_RECORDS_TABLE} WHERE {col} IS NOT NULL AND {col} <> '' ORDER BY {col}",
            token,
            warehouse_id,
            context=f'failed_records_distinct_{column}',
            raise_on_error=False,
        )
        if df is not None and not df.empty:
            return [{'label': str(v), 'value': str(v)} for v in df['value'].dropna().tolist()]
    except Exception:
        pass
    return []


def _build_table(df: pd.DataFrame) -> html.Div:
    if df.empty:
        return empty_state(title='No failed records found', description='No records match the current filters.')

    display_cols = ['table_fqn', 'rule_name', 'column_name', 'severity', 'business_key', 'failure_reason', 'created_at']
    display = df[display_cols].copy().fillna('')
    display.columns = ['Table', 'Rule', 'Column', 'Severity', 'Business Key', 'Failure Reason', 'Detected At']
    display['_record_id'] = df['failure_id'].astype(str)

    return dash_table.DataTable(
        id='fr-datatable',
        data=display.to_dict('records'),
        columns=[{'name': c, 'id': c, 'hidden': c == '_record_id'} for c in display.columns],
        row_selectable='single',
        selected_rows=[],
        page_size=25,
        filter_action='native',
        sort_action='native',
        style_table={'overflowX': 'auto'},
        style_header={
            'backgroundColor': C['bg2'], 'fontWeight': '700', 'fontSize': '12px',
            'border': f"1px solid {C['border']}", 'padding': '10px 12px',
        },
        style_cell={
            'fontSize': '13px', 'padding': '10px 12px', 'border': f"1px solid {C['border']}",
            'maxWidth': '260px', 'overflow': 'hidden', 'textOverflow': 'ellipsis', 'whiteSpace': 'nowrap',
        },
        style_data_conditional=[
            {'if': {'filter_query': '{Severity} = "critical"', 'column_id': 'Severity'}, 'color': C['danger'], 'fontWeight': '700'},
            {'if': {'filter_query': '{Severity} = "warning"', 'column_id': 'Severity'}, 'color': C['warning'], 'fontWeight': '700'},
            {'if': {'row_index': 'odd'}, 'backgroundColor': C['bg4']},
            {'if': {'state': 'selected'}, 'backgroundColor': C['bg2'], 'border': f"1px solid {C['primary']}"},
        ],
    )


def _build_detail_panel(record: dict | None) -> html.Div:
    if not record:
        return html.Div('Select a failed row to inspect evidence.', className='card-copy')
    payload = {}
    try:
        payload = json.loads(record.get('failed_row_json') or '{}')
    except Exception:
        payload = {'raw': record.get('failed_row_json')}
    return html.Div([
        html.Div(className='surface-subtle mb-3', children=[
            html.Div(str(record.get('table_fqn', '')), style={'fontWeight': 700}),
            html.Div(str(record.get('rule_name', '')), className='card-copy'),
            html.Code(str(record.get('business_key', '')), style={'fontSize': '12px'}),
        ]),
        html.Div('Failure reason', className='stacked-label'),
        html.Div(str(record.get('failure_reason', '') or '—'), className='card-copy mb-3'),
        html.Div('Failed row payload', className='stacked-label'),
        html.Pre(json.dumps(payload, indent=2, default=str), className='rule-code'),
    ])


def _kpi_row(df: pd.DataFrame) -> list:
    if df.empty:
        return [dbc.Col(kpi_card('Failed rows', '0', '🧪', tone='purple'), md=3)]
    critical = int((df['severity'].astype(str).str.lower() == 'critical').sum()) if 'severity' in df.columns else 0
    tables = int(df['table_fqn'].nunique()) if 'table_fqn' in df.columns else 0
    rules = int(df['rule_name'].replace('', pd.NA).dropna().nunique()) if 'rule_name' in df.columns else 0
    return [
        dbc.Col(kpi_card('Failed rows', f"{len(df):,}", '🧪', tone='purple'), md=3),
        dbc.Col(kpi_card('Critical', f"{critical:,}", '🚨', tone='danger'), md=3),
        dbc.Col(kpi_card('Tables impacted', f"{tables:,}", '🗂️', tone='cyan'), md=3),
        dbc.Col(kpi_card('Rules impacted', f"{rules:,}", '📐', tone='warning'), md=3),
    ]


def register_callbacks(app):
    @app.callback(
        Output('fr-filter-table', 'options'),
        Output('fr-filter-rule', 'options'),
        Output('fr-filter-date', 'start_date'),
        Output('fr-filter-date', 'end_date'),
        Input('url', 'pathname'),
        Input('monitor-tabs', 'active_tab'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def _init_filters(pathname, monitor_tab, token, wh_id):
        if pathname == '/failed-records':
            pass  # direct route
        elif pathname in ('/monitor', '/') and monitor_tab == 'tab-failed':
            pass  # monitor merged surface — failed records tab active
        else:
            return no_update, no_update, no_update, no_update
        start, end = _date_default_window()
        return (
            _distinct_failure_values('table_fqn', token or '', wh_id or ''),
            _distinct_failure_values('rule_name', token or '', wh_id or ''),
            start,
            end,
        )

    @app.callback(
        Output('fr-table-container', 'children'),
        Output('fr-store-records', 'data'),
        Output('fr-record-count', 'children'),
        Output('fr-kpi-row', 'children'),
        Input('fr-apply-btn', 'n_clicks'),
        Input('fr-refresh-btn', 'n_clicks'),
        State('fr-filter-table', 'value'),
        State('fr-filter-rule', 'value'),
        State('fr-filter-severity', 'value'),
        State('fr-filter-date', 'start_date'),
        State('fr-filter-date', 'end_date'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def _refresh_records(_apply, _refresh, table_fqn, rule_name, severity, start_date, end_date, token, wh_id):
        df = _load_failed_records(table_fqn or '', rule_name or '', severity or '', start_date or '', end_date or '', token or '', wh_id or '')
        return _build_table(df), df.to_dict('records'), f"{len(df):,} failed records", _kpi_row(df)

    @app.callback(
        Output('fr-detail-drawer', 'is_open'),
        Output('fr-detail-body', 'children'),
        Output('fr-ai-explain-btn', 'disabled'),
        Output('fr-store-selected-row', 'data'),
        Input('fr-datatable', 'selected_rows'),
        State('fr-datatable', 'data'),
        State('fr-store-records', 'data'),
        prevent_initial_call=True,
    )
    def _open_drawer(selected_rows, display_rows, records):
        if not selected_rows or not records or not display_rows:
            return False, no_update, True, None
        selected_display = display_rows[selected_rows[0]]
        selected_id = str(selected_display.get('_record_id') or '')
        match = next((row for row in records if str(row.get('failure_id') or '') == selected_id), None)
        return True, _build_detail_panel(match), False, match

    @app.callback(
        Output('fr-ai-modal', 'is_open'),
        Output('fr-ai-output', 'children'),
        Input('fr-ai-explain-btn', 'n_clicks'),
        Input('fr-ai-modal-close', 'n_clicks'),
        State('fr-store-selected-row', 'data'),
        State('ai-config', 'data'),
        prevent_initial_call=True,
    )
    def _ai_explain(open_click, close_click, selected_row, ai_cfg):
        trigger = callback_context.triggered[0]['prop_id'].split('.')[0] if callback_context.triggered else ''
        if trigger == 'fr-ai-modal-close':
            return False, no_update
        if not selected_row:
            return True, html.P('Select a row first.', className='text-muted')

        failed_data = {}
        try:
            failed_data = json.loads(selected_row.get('failed_row_json') or '{}')
        except Exception:
            pass

        from trustgrid.tg_ai import call_ai
        ai_cfg = ai_cfg or {}
        answer = call_ai(
            prompt=(
                f"A data quality rule flagged this row as a failure.\n\n"
                f"Table: {selected_row.get('table_fqn', '')}\n"
                f"Rule: {selected_row.get('rule_name', '')}\n"
                f"Column: {selected_row.get('column_name', '')}\n"
                f"Business Key: {selected_row.get('business_key', '')}\n"
                f"Failure Reason: {selected_row.get('failure_reason', '')}\n"
                f"Failed Row Data:\n{json.dumps(failed_data, indent=2)}\n\n"
                "Provide: root cause, impact, and a concrete next action."
            ),
            system='You are a data quality expert. Be concise and specific. No markdown headers.',
            provider=ai_cfg.get('provider', 'anthropic'),
            api_key=ai_cfg.get('api_key', ''),
        )
        return True, html.Div([
            html.Div(className='surface-subtle mb-3', children=[
                html.Div(str(selected_row.get('table_fqn', '')), style={'fontWeight': 700}),
                html.Div(str(selected_row.get('rule_name', '')), className='card-copy'),
            ]),
            html.Div(str(answer), style={'fontSize': '14px', 'lineHeight': '1.75', 'color': C['text0'], 'whiteSpace': 'pre-wrap'}),
        ])

    @app.callback(
        Output('fr-download', 'data'),
        Input('fr-export-btn', 'n_clicks'),
        State('fr-store-records', 'data'),
        prevent_initial_call=True,
    )
    def _export(_, records):
        if not records:
            return no_update
        return dcc.send_data_frame(pd.DataFrame(records).to_csv, 'failed_records_export.csv', index=False)

    @app.callback(
        Output('fr-acknowledge-modal', 'is_open', allow_duplicate=True),
        Input('fr-acknowledge-btn', 'n_clicks'),
        Input('fr-ack-cancel-btn', 'n_clicks'),
        State('fr-acknowledge-modal', 'is_open'),
        prevent_initial_call=True,
    )
    def _toggle_ack_modal(open_click, cancel_click, is_open):
        return not bool(is_open)

    @app.callback(
        Output('fr-action-feedback', 'children', allow_duplicate=True),
        Output('fr-acknowledge-modal', 'is_open', allow_duplicate=True),
        Input('fr-ack-save-btn', 'n_clicks'),
        State('fr-store-selected-row', 'data'),
        State('fr-ack-notes', 'value'),
        State('fr-ack-expires', 'value'),
        State('fr-ack-jira-key', 'value'),
        State('fr-ack-confluence-id', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def _save_acknowledgment(_, selected_row, notes, expires, jira_key, confluence_id, token, wh_id):
        if not selected_row:
            return dbc.Alert('No row selected.', color='warning'), True
        from trustgrid.services.known_issue_service import acknowledge_failure
        try:
            kid = acknowledge_failure(
                table_fqn=str(selected_row.get('table_fqn') or ''),
                token=token or '',
                warehouse_id=wh_id or '',
                rule_id=str(selected_row.get('rule_id') or ''),
                mapping_id=str(selected_row.get('mapping_id') or ''),
                column_name=str(selected_row.get('column_name') or ''),
                notes=notes or '',
                expires_at=expires or '',
                jira_key=jira_key or '',
                confluence_page_id=confluence_id or '',
            )
            return dbc.Alert(f'Acknowledged. Issue ID: {kid[:8]}…', color='success', duration=5000), False
        except Exception as exc:
            return dbc.Alert(f'Failed: {exc}', color='danger'), True

    @app.callback(
        Output('fr-action-feedback', 'children', allow_duplicate=True),
        Input('fr-jira-btn', 'n_clicks'),
        State('fr-store-selected-row', 'data'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def _create_jira(_, selected_row, token, wh_id):
        if not selected_row:
            return dbc.Alert('No row selected.', color='warning')
        from trustgrid.services.jira_confluence_service import create_jira_ticket, _is_configured, link_ticket_to_issue
        if not _is_configured():
            return dbc.Alert('JIRA not configured. Set JIRA_URL and JIRA_TOKEN environment variables.', color='warning')
        result = create_jira_ticket(
            summary=f"[TrustGrid] {selected_row.get('rule_name') or 'Rule'} failed on {selected_row.get('table_fqn') or ''}",
            description=(
                f"Rule: {selected_row.get('rule_name') or ''}\nTable: {selected_row.get('table_fqn') or ''}\n"
                f"Column: {selected_row.get('column_name', 'N/A')}\nReason: {selected_row.get('failure_reason') or ''}\n\n"
                'Created from TrustGrid Failed Records page.'
            ),
            table_fqn=str(selected_row.get('table_fqn') or ''),
            rule_name=str(selected_row.get('rule_name') or ''),
            severity=str(selected_row.get('severity') or 'warning'),
        )
        if result.get('created'):
            key = result['jira_key']
            try:
                link_ticket_to_issue(
                    known_issue_id='', jira_key=key, table_fqn=str(selected_row.get('table_fqn') or ''),
                    rule_id=str(selected_row.get('rule_id') or ''), mapping_id=str(selected_row.get('mapping_id') or ''),
                    token=token or '', warehouse_id=wh_id or '',
                )
            except Exception:
                pass
            return dbc.Alert(['JIRA ticket created: ', html.A(key, href=result.get('jira_url', '#'), target='_blank')], color='success', duration=6000)
        return dbc.Alert(f"JIRA creation failed: {result.get('error', 'unknown error')}", color='danger')

    @app.callback(
        Output('fr-jira-search-modal', 'is_open'),
        Output('fr-jira-search-results', 'children'),
        Input('fr-jira-search-btn', 'n_clicks'),
        Input('fr-jira-search-close', 'n_clicks'),
        State('fr-store-selected-row', 'data'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def _search_jira(open_click, close_click, selected_row, token, wh_id):
        from dash import ctx
        if ctx.triggered_id == 'fr-jira-search-close':
            return False, no_update
        row = selected_row or {}
        table_fqn = str(row.get('table_fqn') or '')
        from trustgrid.services.jira_confluence_service import search_open_tickets
        tickets = search_open_tickets(table_fqn, token=token or '', warehouse_id=wh_id or '')
        if not tickets:
            content = dbc.Alert(f"No open JIRA tickets found for {table_fqn or 'this table'}.", color='info')
        else:
            content = html.Div([dbc.ListGroup([
                dbc.ListGroupItem([
                    html.Div(className='d-flex justify-content-between', children=[html.Strong(t.get('jira_key', '')), dbc.Badge(t.get('jira_status', ''), color='secondary')]),
                    html.Div(t.get('jira_summary', ''), className='card-copy'),
                    html.A('Open in JIRA', href=t.get('jira_url', '#'), target='_blank', style={'fontSize': '12px'}),
                ]) for t in tickets
            ])])
        return True, content

    @app.callback(
        Output('fr-action-bar', 'style'),
        Output('fr-known-issue-badge', 'style'),
        Output('fr-jira-btn', 'disabled'),
        Output('fr-jira-btn', 'children'),
        Input('fr-store-selected-row', 'data'),
        prevent_initial_call=True,
    )
    def _toggle_action_bar(selected_row):
        from trustgrid.services.jira_confluence_service import _is_configured
        jira_ok = _is_configured()
        if not selected_row:
            return {'display': 'none'}, {'display': 'none'}, not jira_ok, "Create JIRA Ticket"
        badge_style = {'display': 'inline-block'} if selected_row.get('known_issue') else {'display': 'none'}
        jira_label = "Create JIRA Ticket" if jira_ok else "JIRA Not Configured"
        return {'display': 'block'}, badge_style, not jira_ok, jira_label
