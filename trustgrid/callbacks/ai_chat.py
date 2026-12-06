from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd
from dash import Input, Output, State, html, no_update
import dash_bootstrap_components as dbc

try:
    from .common import (
        ai_answer_qa_question,
        br_list,
        trend_frames,
        uc_column_lineage,
        uc_table_lineage,
    )
except ImportError:
    from common import (
        ai_answer_qa_question,
        br_list,
        trend_frames,
        uc_column_lineage,
        uc_table_lineage,
    )


def _default_dates():
    today = datetime.utcnow().date()
    start = today - timedelta(days=7)
    return start.isoformat(), today.isoformat()


def _render_history(history):
    if not history:
        return dbc.Alert('Ask a question about failing tables, failing rules, improved quality, or likely upstream causes. The answer will use your QA history for the selected dates.', color='light')

    cards = []
    for item in reversed(history[-8:]):
        cards.append(html.Div([
            html.Div('You', className='page-eyebrow'),
            html.Div(item.get('question', ''), className='card-copy', style={'marginBottom': '12px'}),
            html.Div('TrustGrid', className='page-eyebrow'),
            html.Div(item.get('summary', ''), className='card-copy'),
            html.Div([
                dbc.Badge(f"Risk: {item.get('risk_level', 'info')}", color='danger' if item.get('risk_level') == 'high' else 'warning' if item.get('risk_level') == 'medium' else 'secondary', className='me-2'),
                dbc.Badge(f"Mode: {item.get('mode', 'heuristic')}", color='primary'),
            ], className='mt-2'),
            html.Div([
                html.Div('Suspected causes', className='card-title-sm mt-3'),
                html.Ul([html.Li(x) for x in item.get('suspected_causes', [])], className='pro-list') if item.get('suspected_causes') else html.Div('No strong root-cause evidence available in the selected window.', className='card-copy'),
                html.Div('Recommended actions', className='card-title-sm mt-3'),
                html.Ul([html.Li(x) for x in item.get('recommended_actions', [])], className='pro-list') if item.get('recommended_actions') else html.Div('No actions suggested.', className='card-copy'),
                html.Div('Follow-up prompts', className='card-title-sm mt-3'),
                html.Ul([html.Li(x) for x in item.get('follow_up_questions', [])], className='pro-list') if item.get('follow_up_questions') else html.Div('No follow-up prompts.', className='card-copy'),
            ]),
        ], className='surface-card mb-3'))
    return cards


def _records(df: pd.DataFrame, cols=None, limit: int = 20):
    if df is None or df.empty:
        return []
    if cols:
        df = df[[c for c in cols if c in df.columns]]
    return df.head(limit).to_dict('records')


def _build_snapshot(token: str, warehouse_id: str, date_from: str, date_to: str, focus_table: str, focus_rule: str):
    metrics, runs, results = trend_frames(
        token,
        warehouse_id,
        date_from=date_from,
        date_to=date_to,
        table_fqns=[focus_table] if focus_table else None,
        rule_names=[focus_rule] if focus_rule else None,
    )

    if metrics is None or metrics.empty:
        metrics = pd.DataFrame(columns=['metric_date','rule_name','table_fqn','failed_count','pass_rate'])
    if results is None or results.empty:
        results = pd.DataFrame(columns=['metric_date','rule_name','table_fqn','status','failure_count'])
    if runs is None or runs.empty:
        runs = pd.DataFrame(columns=['run_id','requested_at','status','failed_checks','passed_checks'])

    top_tables = []
    if not metrics.empty and 'table_fqn' in metrics.columns:
        grp = metrics.groupby('table_fqn', dropna=False).agg(failed_checks=('failed_count', 'sum'), avg_pass_rate=('pass_rate', 'mean')).reset_index()
        grp = grp.sort_values(['failed_checks', 'avg_pass_rate'], ascending=[False, True])
        top_tables = grp.head(10).to_dict('records')

    top_rules = []
    if not metrics.empty and 'rule_name' in metrics.columns:
        grp = metrics.groupby('rule_name', dropna=False).agg(failed_checks=('failed_count', 'sum'), avg_pass_rate=('pass_rate', 'mean')).reset_index()
        grp = grp.sort_values(['failed_checks', 'avg_pass_rate'], ascending=[False, True])
        top_rules = grp.head(10).to_dict('records')

    improved_tables = []
    if not metrics.empty and 'metric_date' in metrics.columns and 'table_fqn' in metrics.columns:
        metric_dates = pd.to_datetime(metrics['metric_date'], errors='coerce')
        if metric_dates.notna().any():
            max_date = metric_dates.max().date()
            min_date = metric_dates.min().date()
            span_days = max(1, (max_date - min_date).days + 1)
            split_date = min_date + timedelta(days=max(1, span_days // 2))
            temp = metrics.copy()
            temp['_metric_date'] = metric_dates
            current = temp[temp['_metric_date'].dt.date >= split_date].groupby('table_fqn').agg(current_pass_rate=('pass_rate', 'mean')).reset_index()
            prior = temp[temp['_metric_date'].dt.date < split_date].groupby('table_fqn').agg(prior_pass_rate=('pass_rate', 'mean')).reset_index()
            merged = current.merge(prior, on='table_fqn', how='inner')
            if not merged.empty:
                merged['delta'] = merged['current_pass_rate'] - merged['prior_pass_rate']
                merged = merged.sort_values('delta', ascending=False)
                improved_tables = merged.head(10).to_dict('records')

    lineage_summary = {}
    if focus_table:
        try:
            tl = uc_table_lineage(focus_table, token, warehouse_id)
            cl = uc_column_lineage(focus_table, token, warehouse_id)
            upstream = []
            downstream = []
            if tl is not None and not tl.empty:
                if 'source_table_full_name' in tl.columns:
                    upstream = [x for x in tl['source_table_full_name'].dropna().astype(str).tolist() if x != focus_table]
                if 'target_table_full_name' in tl.columns:
                    downstream = [x for x in tl['target_table_full_name'].dropna().astype(str).tolist() if x != focus_table]
            lineage_summary = {
                'upstream_tables': list(dict.fromkeys(upstream))[:10],
                'downstream_tables': list(dict.fromkeys(downstream))[:10],
                'column_lineage_samples': _records(cl, ['source_table_full_name', 'source_column_name', 'target_table_full_name', 'target_column_name', 'event_time'], limit=20),
            }
        except Exception:
            lineage_summary = {}

    overview = {
        'date_from': date_from,
        'date_to': date_to,
        'runs': int(len(runs.index)) if hasattr(runs, 'index') else 0,
        'checks': int(metrics['checked_count'].sum()) if 'checked_count' in metrics.columns and not metrics.empty else int(len(metrics.index)),
        'failed_checks': int(metrics['failed_count'].sum()) if 'failed_count' in metrics.columns and not metrics.empty else 0,
        'failed_results': int(results['failure_count'].sum()) if 'failure_count' in results.columns and not results.empty else 0,
    }

    return {
        'overview': overview,
        'focus_table': focus_table,
        'focus_rule': focus_rule,
        'top_failing_tables': top_tables,
        'top_failing_rules': top_rules,
        'improved_tables': improved_tables,
        'recent_runs': _records(runs, ['run_id', 'requested_at', 'status', 'failed_checks', 'passed_checks', 'compute_mode'], limit=15),
        'recent_results': _records(results, ['metric_date', 'rule_name', 'table_fqn', 'status', 'failure_count', 'compute_mode'], limit=25),
        'lineage_summary': lineage_summary,
    }


def register_callbacks(app):
    @app.callback(
        Output('ai-chat-date-from', 'value'),
        Output('ai-chat-date-to', 'value'),
        Output('ai-chat-table', 'options'),
        Output('ai-chat-rule', 'options'),
        Input('url', 'pathname'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def load_ai_chat_defaults(pathname, token, warehouse_id):
        if pathname != '/ai-mode':
            return no_update, no_update, no_update, no_update
        date_from, date_to = _default_dates()
        table_options = []
        rule_options = []
        try:
            metrics, runs, results = trend_frames(token or '', warehouse_id or '', date_from=date_from, date_to=date_to)
            if metrics is not None and not metrics.empty:
                if 'table_fqn' in metrics.columns:
                    table_options = [{'label': x, 'value': x} for x in sorted([x for x in metrics['table_fqn'].dropna().astype(str).unique().tolist() if x])]
                if 'rule_name' in metrics.columns:
                    rule_options = [{'label': x, 'value': x} for x in sorted([x for x in metrics['rule_name'].dropna().astype(str).unique().tolist() if x])]
            if not rule_options:
                rules = br_list(token or '')
                if rules is not None and not rules.empty and 'rule_name' in rules.columns:
                    rule_options = [{'label': str(x), 'value': str(x)} for x in sorted(rules['rule_name'].dropna().astype(str).unique().tolist())]
        except Exception:
            pass
        return date_from, date_to, table_options, rule_options

    @app.callback(
        Output('ai-chat-history', 'data'),
        Output('ai-chat-response-panel', 'children'),
        Output('ai-chat-inline-msg', 'children'),
        Input('ai-chat-submit', 'n_clicks'),
        State('ai-chat-history', 'data'),
        State('ai-chat-question', 'value'),
        State('ai-chat-date-from', 'value'),
        State('ai-chat-date-to', 'value'),
        State('ai-chat-table', 'value'),
        State('ai-chat-rule', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        State('session-ai-provider', 'data'),
        State('session-ai-serving-endpoint', 'data'),
        State('session-ai-databricks-mode', 'data'),
        State('session-ai-gateway-url', 'data'),
        prevent_initial_call=True,
    )
    def answer_ai_chat(n_clicks, history, question, date_from, date_to, focus_table, focus_rule, token, warehouse_id, provider, endpoint, databricks_mode, gateway_url):
        history = history or []
        if not question or not str(question).strip():
            return history, _render_history(history), dbc.Alert('Enter a question first.', color='warning')

        default_from, default_to = _default_dates()
        snapshot = _build_snapshot(token or '', warehouse_id or '', date_from or default_from, date_to or default_to, focus_table or '', focus_rule or '')
        answer = ai_answer_qa_question(
            str(question),
            snapshot,
            provider=provider or 'databricks',
            endpoint=endpoint or '',
            databricks_mode=databricks_mode or '',
            gateway_url=gateway_url or '',
        )
        entry = {
            'question': str(question),
            'summary': answer.get('summary', ''),
            'risk_level': answer.get('risk_level', 'info'),
            'suspected_causes': answer.get('suspected_causes', []) or [],
            'recommended_actions': answer.get('recommended_actions', []) or [],
            'follow_up_questions': answer.get('follow_up_questions', []) or [],
            'mode': answer.get('raw_mode', 'heuristic'),
        }
        history = (history + [entry])[-12:]
        msg = dbc.Alert('AI response generated from QA history, results, and lineage context.' + (' Fallback heuristic mode was used.' if entry['mode'] != 'ai' else ''), color='success' if entry['mode'] == 'ai' else 'info')
        return history, _render_history(history), msg
