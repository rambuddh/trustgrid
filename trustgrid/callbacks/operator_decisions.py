from __future__ import annotations

from dash import Input, Output, State, html, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_config import DB_TOKEN_ENV


def _resolved_token(token):
    return (token or DB_TOKEN_ENV or "").strip()


def register_callbacks(app):
    @app.callback(
        Output('od-grid', 'data'),
        Output('od-signals-panel', 'children'),
        Input('url', 'pathname'),
        Input('od-refresh-btn', 'n_clicks'),
        Input('od-submit', 'n_clicks'),
        Input('investigate-tabs', 'active_tab'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def load_decisions(pathname, _refresh, _submit, investigate_tab, token, warehouse_id):
        if pathname == '/operator-decisions':
            pass  # direct route
        elif pathname == '/investigate' and investigate_tab == 'tab-decisions':
            pass  # investigate merged surface — decisions tab
        else:
            return no_update, no_update
        t = _resolved_token(token)
        if not t:
            return [], dbc.Alert('Set a session token to load decisions.', color='warning')
        try:
            from trustgrid.services.operator_decision_service import list_decisions, derive_learning_signals
            decisions = list_decisions(token=t, warehouse_id=warehouse_id or '', limit=200)
        except Exception as exc:
            return [], dbc.Alert(f'Load failed: {exc}', color='danger')
        rows = []
        for d in decisions:
            rows.append({
                'decision_kind': d.get('decision_kind', ''),
                'table_fqn': d.get('table_fqn', ''),
                'rule_name': d.get('rule_name', ''),
                'actor': d.get('actor', ''),
                'reason': (d.get('reason') or '')[:100],
                'created_at': str(d.get('created_at', ''))[:19],
            })
        signals = derive_learning_signals(decisions)
        panel = _render_signals(signals)
        return rows, panel

    @app.callback(
        Output('od-feedback', 'children'),
        Input('od-submit', 'n_clicks'),
        State('od-kind', 'value'),
        State('od-table', 'value'),
        State('od-rule', 'value'),
        State('od-reason', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def submit_decision(_n, kind, table, rule, reason, token, warehouse_id):
        if not (kind and (table or rule)):
            return dbc.Alert('Pick a kind and supply at least a table or rule name.', color='warning')
        t = _resolved_token(token)
        if not t:
            return dbc.Alert('No session token — set one in Settings.', color='warning')
        try:
            from trustgrid.services.operator_decision_service import OperatorDecision, record_decision
            decision = OperatorDecision(
                decision_kind=str(kind),
                table_fqn=(table or '').strip(),
                rule_name=(rule or '').strip(),
                reason=(reason or '').strip(),
                entity_type='manual',
                entity_key=(rule or table or 'manual').strip(),
            )
            decision_id = record_decision(decision, token=t, warehouse_id=warehouse_id or '')
        except Exception as exc:
            return dbc.Alert(f'Record failed: {exc}', color='danger')
        return dbc.Alert(f'Recorded ({decision_id[:8]}…).', color='success')


def _render_signals(signals: dict) -> html.Div:
    def _section(title, items, formatter, color):
        if not items:
            return html.Div([
                dbc.Badge(title, color='secondary', className='me-2 mb-1'),
                html.Span('— none —', className='text-muted', style={'fontSize': '12px'}),
            ], className='mb-2')
        rendered = [html.Li(formatter(it), className='card-copy') for it in items[:6]]
        return html.Div([
            dbc.Badge(f'{title} ({len(items)})', color=color, className='me-2 mb-1'),
            html.Ul(rendered, className='pro-list'),
        ], className='mb-2')

    return html.Div([
        _section('Auto-suppress candidates',
                 signals.get('suppress_candidates', []),
                 lambda x: f"{x.get('rule_name', '?')} · {x.get('table_fqn', '?')} · {x['count']}× suppressed",
                 'warning'),
        _section('False-positive rules',
                 signals.get('false_positive_rules', []),
                 lambda x: f"{x['rule_name']} · rejects {x['rejects']} / approves {x['approves']}",
                 'danger'),
        _section('Threshold-tune candidates',
                 signals.get('tune_candidates', []),
                 lambda x: f"{x['rule_name']} · {x['count']}× tuned",
                 'primary'),
        _section('Escalation hotspots',
                 signals.get('escalation_hotspots', []),
                 lambda x: f"{x['table_fqn']} · {x['count']} escalations",
                 'danger'),
        html.Div(f"{signals.get('decision_count', 0)} decisions analysed",
                 className='text-muted mt-2', style={'fontSize': '11px'}),
    ])
