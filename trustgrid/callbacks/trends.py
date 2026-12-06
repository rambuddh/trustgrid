from __future__ import annotations

import pandas as pd
import plotly.express as px
from dash import Input, Output, State, dash_table, dcc, html, no_update
import dash_bootstrap_components as dbc

try:
    from .common import DB_TOKEN_ENV, db_error_page, empty_state, kpi_card, trend_frames, polished_chart_layout
except Exception:
    from common import DB_TOKEN_ENV, db_error_page, empty_state, kpi_card, trend_frames, polished_chart_layout


def _shorten_axis(text: str, limit: int = 32) -> str:
    text = str(text or '')
    return text if len(text) <= limit else text[: limit - 3] + '...'


def _build_filter_options(metrics_df: pd.DataFrame, results_df: pd.DataFrame):
    table_values = set()
    rule_values = set()
    if metrics_df is not None and not metrics_df.empty:
        if 'table_fqn' in metrics_df.columns:
            table_values.update(x for x in metrics_df['table_fqn'].dropna().astype(str).tolist() if x.strip())
        if 'rule_name' in metrics_df.columns:
            rule_values.update(x for x in metrics_df['rule_name'].dropna().astype(str).tolist() if x.strip())
    if results_df is not None and not results_df.empty:
        if 'table_fqn' in results_df.columns:
            table_values.update(x for x in results_df['table_fqn'].dropna().astype(str).tolist() if x.strip())
        if 'rule_name' in results_df.columns:
            rule_values.update(x for x in results_df['rule_name'].dropna().astype(str).tolist() if x.strip())
    return ([{'label': x, 'value': x} for x in sorted(table_values)], [{'label': x, 'value': x} for x in sorted(rule_values)])


def register_callbacks(app):
    @app.callback(
        Output('trends-table-filter', 'options'),
        Output('trends-rule-filter', 'options'),
        Input('url', 'pathname'),
        Input('monitor-tabs', 'active_tab'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def load_trends_filters(pathname, monitor_tab, token, warehouse_id):
        if pathname == '/trends':
            pass  # direct route
        elif pathname in ('/monitor', '/') and monitor_tab == 'tab-trends':
            pass  # monitor merged surface — trends tab active
        else:
            return no_update, no_update
        t = token or DB_TOKEN_ENV or ''
        try:
            metrics_df, _runs_df, results_df = trend_frames(t, warehouse_id or '')
        except Exception:
            return [], []
        return _build_filter_options(metrics_df, results_df)

    @app.callback(
        Output('trends-kpis', 'children'),
        Output('trends-chart-panel', 'children'),
        Output('trends-table-panel', 'children'),
        Input('url', 'pathname'),
        Input('trends-refresh-btn', 'n_clicks'),
        Input('monitor-tabs', 'active_tab'),
        State('trends-date-range', 'start_date'),
        State('trends-date-range', 'end_date'),
        State('trends-table-filter', 'value'),
        State('trends-rule-filter', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def load_trends(pathname, _refresh, monitor_tab, start_date, end_date, table_fqns, rule_names, token, warehouse_id):
        if pathname == '/trends':
            pass  # direct route
        elif pathname in ('/monitor', '/') and monitor_tab == 'tab-trends':
            pass  # monitor merged surface — trends tab active
        else:
            return no_update, no_update, no_update
        t = token or DB_TOKEN_ENV or ''
        try:
            metrics_df, runs_df, results_df = trend_frames(t, warehouse_id or '', date_from=start_date or '', date_to=end_date or '', table_fqns=table_fqns or [], rule_names=rule_names or [])
        except Exception as exc:
            return html.Div(), db_error_page('Trends', exc), html.Div()
        if metrics_df.empty:
            return html.Div(), empty_state('No trend data yet', 'Run some rules first so the app can build metrics over time.'), html.Div()

        metrics_df = metrics_df.copy()
        if 'metric_date' in metrics_df.columns:
            metrics_df['metric_date'] = pd.to_datetime(metrics_df['metric_date'])

        total_checks = int(metrics_df['checked_count'].fillna(0).sum()) if 'checked_count' in metrics_df.columns else len(metrics_df)
        failed_checks = int(metrics_df['failed_count'].fillna(0).sum()) if 'failed_count' in metrics_df.columns else 0
        passed_checks = max(total_checks - failed_checks, 0)
        pass_rate = round((passed_checks / total_checks) * 100, 1) if total_checks else 0.0
        total_runs = 0 if runs_df.empty else len(runs_df)
        kpis = dbc.Row([
            dbc.Col(kpi_card('Runs', total_runs, '▶️', 'primary'), md=3),
            dbc.Col(kpi_card('Checks', total_checks, '🧪', 'secondary'), md=3),
            dbc.Col(kpi_card('Failed checks', failed_checks, '⛔', 'danger'), md=3),
            dbc.Col(kpi_card('Pass rate', f'{pass_rate}%', '✅', 'success'), md=3),
        ], className='g-3 mb-3')

        daily = metrics_df.groupby('metric_date', as_index=False).agg({'checked_count': 'sum', 'failed_count': 'sum'}).sort_values('metric_date')
        daily['passed_count'] = daily['checked_count'] - daily['failed_count']
        daily['pass_rate_pct'] = (daily['passed_count'] / daily['checked_count'].replace(0, 1)) * 100.0

        pass_fig = px.line(daily, x='metric_date', y='pass_rate_pct', markers=True)
        pass_fig.update_traces(line=dict(width=3, color='#4f46e5', shape='spline', smoothing=0.7), marker=dict(size=7, color='#4f46e5'), hovertemplate='<b>%{x|%b %d, %Y %H:%M:%S}</b><br>Pass rate: %{y:.1f}%<extra></extra>')
        pass_fig.update_layout(**polished_chart_layout(title='', height=320, yaxis_title='Pass rate %', xaxis_title=''))
        pass_fig.update_xaxes(tickformat='%b %d', showgrid=False, showspikes=True, spikecolor='rgba(79,70,229,0.22)')
        pass_fig.update_yaxes(range=[0, 100])

        fail_fig = px.bar(daily, x='metric_date', y='failed_count')
        fail_fig.update_traces(marker=dict(color='#ef4444'), opacity=0.7, hovertemplate='<b>%{x|%b %d, %Y %H:%M:%S}</b><br>Failed checks: %{y}<extra></extra>')
        fail_fig.update_layout(**polished_chart_layout(title='', height=320, yaxis_title='Failed checks', xaxis_title=''))
        fail_fig.update_xaxes(tickformat='%b %d', showgrid=False)

        top_tables = metrics_df.groupby('table_fqn', as_index=False)['failed_count'].sum().sort_values('failed_count', ascending=False).head(10)
        top_tables['table_fqn_short'] = top_tables['table_fqn'].apply(_shorten_axis)
        tables_fig = px.bar(top_tables, x='failed_count', y='table_fqn_short', orientation='h')
        tables_fig.update_traces(marker=dict(color='#f97316'), hovertemplate='%{customdata[0]}<br>Failed checks: %{x}<extra></extra>', customdata=top_tables[['table_fqn']].values)
        tables_fig.update_layout(**polished_chart_layout(title='', height=340, yaxis_title='', xaxis_title='Failed checks'))
        tables_fig.update_yaxes(categoryorder='total ascending', showgrid=False)
        tables_fig.update_xaxes(showgrid=True, gridcolor='rgba(148,163,184,0.14)')

        top_rules = metrics_df.groupby('rule_name', as_index=False)['failed_count'].sum().sort_values('failed_count', ascending=False).head(10)
        top_rules['rule_name_short'] = top_rules['rule_name'].apply(_shorten_axis)
        rules_fig = px.bar(top_rules, x='failed_count', y='rule_name_short', orientation='h')
        rules_fig.update_traces(marker=dict(color='#0ea5e9'), hovertemplate='%{customdata[0]}<br>Failed checks: %{x}<extra></extra>', customdata=top_rules[['rule_name']].values)
        rules_fig.update_layout(**polished_chart_layout(title='', height=340, yaxis_title='', xaxis_title='Failed checks'))
        rules_fig.update_yaxes(categoryorder='total ascending', showgrid=False)
        rules_fig.update_xaxes(showgrid=True, gridcolor='rgba(148,163,184,0.14)')

        if not results_df.empty:
            latest_results = results_df.copy().sort_values('metric_date', ascending=False).head(15)
        else:
            latest_results = pd.DataFrame(columns=['metric_date', 'table_fqn', 'rule_name', 'failure_count', 'status'])
        latest_tbl = dash_table.DataTable(
            id='trends-latest-results-table',
            data=latest_results.fillna('').to_dict('records'),
            columns=[{'name': c.replace('_', ' ').title(), 'id': c} for c in latest_results.columns],
            style_table={'overflowX': 'auto'},
            style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700', 'border': '1px solid #E2E8F0'},
            style_cell={'backgroundColor': '#FFFFFF', 'color': '#334155', 'border': '1px solid #F1F5F9', 'fontSize': '12px', 'padding': '10px 12px', 'whiteSpace': 'normal', 'height': 'auto'},
            page_size=8,
        )

        chart_panel = html.Div([
            dbc.Row([
                dbc.Col(html.Div([html.Div('Pass rate trend', className='card-title-sm'), html.Div('Clean date labels with detailed timestamps on hover.', className='card-copy'), dcc.Graph(figure=pass_fig, config={'displayModeBar': False})], className='chart-card'), md=6),
                dbc.Col(html.Div([html.Div('Failed checks trend', className='card-title-sm'), html.Div('Use this to spot spikes quickly across the selected window.', className='card-copy'), dcc.Graph(figure=fail_fig, config={'displayModeBar': False})], className='chart-card'), md=6),
            ], className='g-3'),
            dbc.Row([
                dbc.Col(html.Div([html.Div('Top failing tables', className='card-title-sm'), html.Div('Prioritize the most affected datasets first.', className='card-copy'), dcc.Graph(figure=tables_fig, config={'displayModeBar': False})], className='chart-card'), md=6),
                dbc.Col(html.Div([html.Div('Top failing rules', className='card-title-sm'), html.Div('Focus on the most unstable checks first.', className='card-copy'), dcc.Graph(figure=rules_fig, config={'displayModeBar': False})], className='chart-card'), md=6),
            ], className='g-3 mt-1'),
            dbc.Row([
                dbc.Col(html.Div([html.Div('Latest notable results', className='card-title-sm'), html.Div(latest_tbl, className='surface-card tight')], className='chart-card'), md=12),
            ], className='g-3 mt-1'),
        ], className='fade-in')

        detail_cols = [c for c in ['metric_date', 'table_fqn', 'rule_name', 'column_name', 'checked_count', 'failed_count', 'pass_rate', 'status', 'compute_mode'] if c in metrics_df.columns]
        detail_df = metrics_df[detail_cols].fillna('')
        detail_tbl = dash_table.DataTable(
            id='trends-detail-table',
            data=detail_df.to_dict('records'),
            columns=[{'name': c.replace('_', ' ').title(), 'id': c} for c in detail_df.columns],
            style_table={'overflowX': 'auto'},
            style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700', 'border': '1px solid #E2E8F0'},
            style_cell={'backgroundColor': '#FFFFFF', 'color': '#334155', 'border': '1px solid #F1F5F9', 'fontSize': '12px', 'padding': '10px 12px'},
            style_data_conditional=[{'if': {'row_index': 'odd'}, 'backgroundColor': '#F8FAFC'}],
            page_size=15, sort_action='native', filter_action='native',
        )
        return kpis, chart_panel, html.Div(detail_tbl, className='surface-card fade-in')
