from __future__ import annotations

from dash import Input, Output, State, html, no_update
import dash_bootstrap_components as dbc

from trustgrid.tg_components import kpi_card
from trustgrid.tg_config import DB_TOKEN_ENV


_CHART_LAYOUT = dict(
    margin=dict(l=28, r=24, t=10, b=60),
    plot_bgcolor='#ffffff',
    paper_bgcolor='rgba(0,0,0,0)',
    font=dict(family='Inter, Segoe UI, sans-serif', size=12, color='#334155'),
    xaxis=dict(showgrid=False, zeroline=False, tickangle=-30),
    yaxis=dict(showgrid=True, gridcolor='rgba(148,163,184,0.16)', zeroline=False,
               title='|z-score|'),
    showlegend=False,
)


def _blank_fig(msg: str) -> dict:
    return {
        'data': [],
        'layout': {
            **_CHART_LAYOUT,
            'annotations': [{
                'text': msg, 'xref': 'paper', 'yref': 'paper',
                'x': 0.5, 'y': 0.5, 'showarrow': False,
                'font': {'size': 13, 'color': '#94A3B8'},
            }],
        },
    }


def _apply_filters(anomalies: list[dict], severity: str, metric_kind: str) -> list[dict]:
    filtered = list(anomalies or [])
    if severity and severity != 'all':
        filtered = [a for a in filtered if str(a.get('severity', '')).lower() == severity]
    if metric_kind and metric_kind != 'all':
        def _match(a):
            m = str(a.get('metric', '')).lower()
            if metric_kind == 'check_count':
                return m.startswith('check_count')
            return m == metric_kind
        filtered = [a for a in filtered if _match(a)]
    return filtered


def register_callbacks(app):
    @app.callback(
        Output('ad-kpi-total', 'children'),
        Output('ad-kpi-critical', 'children'),
        Output('ad-kpi-warning', 'children'),
        Output('ad-kpi-tables', 'children'),
        Output('ad-grid', 'data'),
        Output('ad-zscore-chart', 'figure'),
        Output('ad-feedback', 'children'),
        Input('url', 'pathname'),
        Input('ad-refresh-btn', 'n_clicks'),
        Input('monitor-tabs', 'active_tab'),
        Input('investigate-tabs', 'active_tab'),
        Input('ad-filter-severity', 'value'),
        Input('ad-filter-metric', 'value'),
        Input('ad-lookback-days', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def load_anomalies(pathname, _n, monitor_tab, investigate_tab, severity, metric_kind, lookback_days, token, warehouse_id):
        if pathname == '/anomalies':
            pass  # direct route
        elif pathname in ('/monitor', '/') and monitor_tab == 'tab-anomalies':
            pass  # monitor merged surface — anomalies tab active
        elif pathname == '/investigate' and investigate_tab == 'tab-anom-detail':
            pass  # investigate merged surface — anomaly detail tab
        else:
            return (no_update,) * 7
        t = (token or DB_TOKEN_ENV or '').strip()
        blank_fig = _blank_fig('Configure token + warehouse in Settings.')
        if not t:
            msg = dbc.Alert('No token — set one in Settings.', color='warning')
            return (
                kpi_card('Anomalies found', '—', '📈', 'warning'),
                kpi_card('Critical', '—', '🚨', 'danger'),
                kpi_card('Warning', '—', '⚠️', 'warning'),
                kpi_card('Tables affected', '—', '🗂️', 'secondary'),
                [], blank_fig, msg,
            )
        try:
            from trustgrid.services.anomaly_service import detect_anomalies
            anomalies = detect_anomalies(
                t, warehouse_id or '',
                lookback_days=int(lookback_days or 14),
                z_threshold=2.0,
            )
        except Exception as exc:
            msg = dbc.Alert(f'Detection failed: {exc}', color='danger')
            return (
                kpi_card('Anomalies found', 0, '📈', 'warning'),
                kpi_card('Critical', 0, '🚨', 'danger'),
                kpi_card('Warning', 0, '⚠️', 'warning'),
                kpi_card('Tables affected', 0, '🗂️', 'secondary'),
                [], _blank_fig('Detection error.'), msg,
            )

        filtered = _apply_filters(anomalies, severity or 'all', metric_kind or 'all')
        total = len(filtered)
        critical = sum(1 for a in filtered if a.get('severity') == 'critical')
        warning = sum(1 for a in filtered if a.get('severity') == 'warning')
        tables = len({a.get('table_fqn') for a in filtered if a.get('table_fqn')})

        rows = []
        for a in filtered:
            rows.append({
                'severity': a.get('severity', ''),
                'metric': a.get('metric', ''),
                'table_fqn': a.get('table_fqn', ''),
                'current_value': a.get('current_value'),
                'mean': a.get('mean'),
                'stddev': a.get('stddev'),
                'z_score': a.get('z_score'),
                'message': a.get('message', ''),
            })

        # Top 10 by |z|
        if filtered:
            top = sorted(filtered, key=lambda x: abs(float(x.get('z_score', 0) or 0)), reverse=True)[:10]
            labels = [f"{str(a.get('table_fqn', '?')).split('.')[-1][:20]} · {a.get('metric', '?')}" for a in top]
            z_abs = [abs(float(a.get('z_score', 0) or 0)) for a in top]
            colors = ['#DC2626' if a.get('severity') == 'critical' else '#F59E0B' for a in top]
            fig = {
                'data': [{
                    'type': 'bar', 'x': labels, 'y': z_abs,
                    'marker': {'color': colors},
                    'text': [f"{v:.2f}σ" for v in z_abs],
                    'textposition': 'outside',
                }],
                'layout': _CHART_LAYOUT,
            }
        else:
            fig = _blank_fig('No anomalies in the current window.')

        feedback = dbc.Badge(
            f'{total} anomaly row(s) after filters',
            color='primary' if total == 0 else ('danger' if critical else 'warning'),
            pill=True,
        )

        return (
            kpi_card('Anomalies found', total, '📈', 'warning'),
            kpi_card('Critical', critical, '🚨', 'danger'),
            kpi_card('Warning', warning, '⚠️', 'warning'),
            kpi_card('Tables affected', tables, '🗂️', 'secondary'),
            rows, fig, feedback,
        )
