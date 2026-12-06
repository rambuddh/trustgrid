from trustgrid.callbacks.common import *
from plotly.subplots import make_subplots
import plotly.graph_objects as go
import plotly.express as px
from trustgrid.services.execution_service import sync_workflow_run_status

def _shorten_axis(text: str, limit: int = 34) -> str:
    text = str(text or '')
    return text if len(text) <= limit else text[: limit - 3] + '...'


def register_callbacks(app):
    @app.callback(
        Output('home-overview-panel', 'children'),
        Output('home-next-step-panel', 'children'),
        Input('url', 'pathname'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def load_home_dashboard(pathname, token, warehouse_id):
        if pathname != '/get-started':
            return no_update, no_update

        t = token or DB_TOKEN_ENV or ''
        try:
            metrics_df, runs_df, results_df = trend_frames(t, warehouse_id or '')
            maps_df = map_list(t, warehouse_id=warehouse_id or '')
            rules_df = br_list(t, warehouse_id=warehouse_id or '')
            monitored_df = qry(f"SELECT table_name, is_monitored, active_rule_count, trigger_mode, activation_mode FROM {MONITOR_TABLE}", t, warehouse_id or '')
        except Exception as exc:
            return db_error_page('Home overview', exc), html.Div()

        total_runs = 0 if runs_df.empty else len(runs_df)
        total_rules = 0 if rules_df.empty else len(rules_df)
        active_rules = 0 if rules_df.empty else int(rules_df.get('is_active', False).fillna(False).astype(bool).sum())
        active_mappings = 0 if maps_df.empty else int((maps_df.get('effective_status', '') == 'active').sum())
        monitored_tables = 0 if monitored_df.empty else int(monitored_df.get('table_name', pd.Series(dtype=str)).nunique())

        pass_rate = 0.0
        failed_total = 0
        checked_total = 0
        if not metrics_df.empty and 'checked_count' in metrics_df.columns:
            checked_total = int(metrics_df['checked_count'].fillna(0).sum() or 0)
            failed_total = int(metrics_df['failed_count'].fillna(0).sum()) if 'failed_count' in metrics_df.columns else 0
            if checked_total > 0:
                pass_rate = round(((checked_total - failed_total) / checked_total) * 100, 1)

        if metrics_df.empty:
            overview = html.Div([
                empty_state('No quality telemetry yet', 'Run a few checks to see home-page KPIs, trend lines, and failure summaries.'),
            ])
            next_steps = html.Div([
                html.Div([
                    html.Div('Suggested next steps', className='card-title-sm'),
                    html.Ul([
                        html.Li('Open Design Coverage and inspect your first table.'),
                        html.Li('Generate a rules pack, then activate selected rules.'),
                        html.Li('Use Run Rules to create the first metrics history for this dashboard.'),
                    ], className='metric-bullet'),
                ], className='surface-card'),
            ])
            return overview, next_steps

        daily = (
            metrics_df.groupby('metric_date', as_index=False)
            .agg({'checked_count': 'sum', 'failed_count': 'sum'})
            .sort_values('metric_date')
        )
        daily['metric_date'] = pd.to_datetime(daily['metric_date'])
        daily['passed_count'] = daily['checked_count'] - daily['failed_count']
        daily['pass_rate_pct'] = (daily['passed_count'] / daily['checked_count'].replace(0, 1)) * 100.0

        fig = make_subplots(specs=[[{'secondary_y': True}]])
        fig.add_trace(
            go.Scatter(
                x=daily['metric_date'], y=daily['pass_rate_pct'], name='Pass rate %',
                mode='lines+markers',
                line=dict(width=3, color='#4f46e5', shape='spline', smoothing=0.7),
                marker=dict(size=7, color='#4f46e5'),
                hovertemplate='<b>%{x|%b %d, %Y %H:%M:%S}</b><br>Pass rate: %{y:.1f}%<extra></extra>',
            ), secondary_y=False
        )
        fig.add_trace(
            go.Bar(
                x=daily['metric_date'], y=daily['failed_count'], name='Failed checks',
                opacity=0.30, marker=dict(color='#ef4444'),
                hovertemplate='<b>%{x|%b %d, %Y %H:%M:%S}</b><br>Failed checks: %{y}<extra></extra>',
            ), secondary_y=True
        )
        fig.update_layout(**polished_chart_layout(title='', height=330, yaxis_title='Pass rate %', xaxis_title=''))
        fig.update_xaxes(tickformat='%b %d', showgrid=False, showspikes=True, spikecolor='rgba(79,70,229,0.18)')
        fig.update_yaxes(range=[0, 100], secondary_y=False)
        fig.update_yaxes(rangemode='tozero', secondary_y=True, showgrid=False)

        top_tables = (
            metrics_df.groupby('table_fqn', as_index=False)['failed_count']
            .sum()
            .sort_values('failed_count', ascending=False)
            .head(5)
        )
        top_tables['table_fqn_short'] = top_tables['table_fqn'].apply(_shorten_axis)        

        if top_tables.empty:
            top_table_fig = px.bar(
                x=[],
                y=[],
                orientation='h',
                template='plotly_white',
            )
        else:
            top_table_fig = px.bar(
                top_tables,
                x='failed_count',
                y='table_fqn_short',
                orientation='h',
                template='plotly_white',
            )
            top_table_fig.update_traces(
                marker_color='#0EA5E9',
                hovertemplate='%{customdata[0]}<br>Failed checks: %{x}<extra></extra>',
                customdata=top_tables[['table_fqn']].values,
            )       

        top_table_fig.update_layout(**polished_chart_layout(title='', height=300, yaxis_title='', xaxis_title='Failed checks'))
        top_table_fig.update_yaxes(categoryorder='total ascending', showgrid=False)
        top_table_fig.update_xaxes(showgrid=True, gridcolor='rgba(148,163,184,0.12)')

        latest_result_rows = []
        if not results_df.empty:
            temp = results_df.copy().sort_values('metric_date', ascending=False).head(4)
            for _, row in temp.iterrows():
                latest_result_rows.append(html.Div([
                    html.Div('⚠️', className='home-summary-item-icon'),
                    html.Div([
                        html.Div(f"{row.get('table_fqn', 'Unknown table')}", className='card-title-sm'),
                        html.Div(f"Rule: {row.get('rule_name', 'Unknown rule')} • Status: {row.get('status', 'unknown')} • Failures: {row.get('failure_count', 0)}", className='card-copy'),
                    ])
                ], className='home-summary-item'))

        summary_bullets = []
        if not top_tables.empty:
            top_name = top_tables.iloc[0].get('table_fqn', 'Unknown table')
            top_fail = int(top_tables.iloc[0].get('failed_count', 0) or 0)
            summary_bullets.append(html.Li(f'Top current risk: {top_name} with {top_fail} failed checks in the selected history.', className='card-copy'))
        if not runs_df.empty:
            latest_run = runs_df.iloc[0]
            summary_bullets.append(html.Li(f"Latest run status: {latest_run.get('status', 'unknown')} via {latest_run.get('compute_mode', 'unknown') }.", className='card-copy'))
        summary_bullets.append(html.Li(f'{active_mappings} active mappings currently cover {monitored_tables} monitored table(s).', className='card-copy'))

        overview = html.Div([
            dcc.Interval(id='home-active-runs-interval', interval=120000, n_intervals=0, disabled=False),
            html.Div(id='home-active-runs-toast-area'),
            html.Div([
                html.Div([
                    dbc.Row([
                        dbc.Col(kpi_card('Runs', total_runs, '▶️', 'primary'), md=3),
                        dbc.Col(kpi_card('Active rules', active_rules, '✅', 'success'), md=3),
                        dbc.Col(kpi_card('Active mappings', active_mappings, '🧩', 'secondary'), md=3),
                        dbc.Col(kpi_card('Pass rate', f'{pass_rate}%', '📈', 'purple'), md=3),
                    ], className='g-3'),
                    html.Div([
                        html.Div([
                            html.Div('Quality signal', className='card-title-sm'),
                            html.Div('Pass rate and failed checks over time. Precise timestamps appear on hover.', className='card-copy'),
                        ], className='graph-title-row'),
                        dcc.Graph(figure=fig, config={'displayModeBar': False})
                    ], className='chart-card mt-3'),
                ]),
                html.Div([
                    html.Div([
                        html.Div('AI-style operational summary', className='card-title-sm'),
                        html.Div('A concise briefing of what matters right now and the fastest next actions.', className='card-copy'),
                    ], className='graph-title-row'),
                    html.Div([
                        html.Div('📌', className='home-summary-item-icon'),
                        html.Div([
                            html.Div('What needs attention', className='card-title-sm'),
                            html.Ul(summary_bullets or [html.Li('No issues detected yet.')], className='metric-bullet'),
                        ]),
                    ], className='home-summary-item'),
                    html.Div(latest_result_rows or [html.Div([
                        html.Div('✅', className='home-summary-item-icon'),
                        html.Div([
                            html.Div('No recent failing results', className='card-title-sm'),
                            html.Div('Run rules to populate this panel with recent rule outcomes.', className='card-copy'),
                        ])
                    ], className='home-summary-item')], className='home-summary-list mt-3'),
                    html.Div([
                        dcc.Link(html.Div([
                            html.Div('Open AI Mode', className='quick-action-title'),
                            html.Div('Chat about failing tables, improving rules, and date-specific issues.', className='quick-action-copy'),
                        ], className='quick-action-card'), href='/ai-mode'),
                    ], className='mt-3'),
                ], className='surface-card')
            ], className='home-hero-grid'),
            dbc.Row([
                dbc.Col(html.Div([
                    html.Div('Most affected tables', className='card-title-sm'),
                    html.Div('Use this to immediately focus investigation.', className='card-copy'),
                    dcc.Graph(figure=top_table_fig, config={'displayModeBar': False})
                ], className='chart-card h-100'), md=6),
                dbc.Col(html.Div([
                    html.Div('Coverage snapshot', className='card-title-sm'),
                    html.Div('A quick operational picture of adoption and monitoring.', className='card-copy'),
                    html.Div([
                        html.Div([html.Div('Rules in catalog', className='config-key'), dbc.Badge(str(total_rules), color='primary', className='status-chip')], className='config-row'),
                        html.Div([html.Div('Monitored tables', className='config-key'), dbc.Badge(str(monitored_tables), color='secondary', className='status-chip')], className='config-row'),
                        html.Div([html.Div('Failed checks', className='config-key'), dbc.Badge(str(failed_total), color='danger', className='status-chip')], className='config-row'),
                    ], className='config-grid mt-3')
                ], className='surface-card h-100'), md=6),
            ], className='g-3'),
        ], className='fade-in')

        # AI-detected anomalies and freshness issues
        anomaly_cards = []
        stale_cards = []
        try:
            from trustgrid.services.anomaly_service import detect_anomalies as _detect_anomalies
            anomalies = _detect_anomalies(t, warehouse_id or '', lookback_days=7, z_threshold=2.5)
            for a in anomalies[:3]:
                sev = a.get('severity', 'warning')
                anomaly_cards.append(html.Div([
                    html.Div([
                        html.Span('🔴 ' if sev == 'critical' else '🟡 '),
                        html.Span(a.get('table_fqn', ''), className='fw-semibold', style={'fontSize': '12px'}),
                    ]),
                    html.Div(a.get('message', ''), className='card-copy', style={'fontSize': '11px'}),
                ], className='surface-subtle mb-2', style={'padding': '8px 10px', 'borderRadius': '10px'}))
        except Exception:
            pass

        try:
            from trustgrid.services.freshness_service import check_stale_tables
            stale = check_stale_tables(t, warehouse_id or '')
            for s in stale[:3]:
                stale_cards.append(html.Div([
                    html.Span('⏰ ', style={'fontSize': '14px'}),
                    html.Span(s.get('table_fqn', ''), className='fw-semibold', style={'fontSize': '12px'}),
                    html.Span(f" — {s.get('hours_since_refresh', '?')}h since refresh", className='card-copy ms-2', style={'fontSize': '11px'}),
                ], className='surface-subtle mb-2', style={'padding': '8px 10px', 'borderRadius': '10px'}))
        except Exception:
            pass

        ai_insights_panel = html.Div()
        if anomaly_cards or stale_cards:
            children = []
            if anomaly_cards:
                children.append(html.Div('AI-detected anomalies', className='card-title-sm mb-2'))
                children.extend(anomaly_cards)
            if stale_cards:
                children.append(html.Div('Stale tables', className='card-title-sm mt-3 mb-2'))
                children.extend(stale_cards)
            ai_insights_panel = html.Div(children, className='surface-card mt-3 fade-in')

        autonomy_panel = html.Div()
        try:
            from trustgrid.services.autonomous_engine import build_autonomy_overview
            autonomy = build_autonomy_overview(t, warehouse_id or '')
            incident_rows = autonomy.get('open_incidents') or []
            learning_rows = autonomy.get('learning_recommendations') or []
            autonomy_panel = html.Div([
                html.Div('Autonomous engine snapshot', className='card-title-sm'),
                html.Div('A control-tower view of what AI would tune, triage, or escalate next.', className='card-copy mb-3'),
                html.Div([
                    html.Div([html.Div('Open incidents', className='config-key'), dbc.Badge(str((autonomy.get('incident_stats') or {}).get('open_incidents', len(incident_rows))), color='danger', className='status-chip')], className='config-row'),
                    html.Div([html.Div('Critical incidents', className='config-key'), dbc.Badge(str((autonomy.get('incident_stats') or {}).get('critical_open', sum(1 for r in incident_rows if r.get('severity') == 'critical'))), color='warning', className='status-chip')], className='config-row'),
                    html.Div([html.Div('Learning recommendations', className='config-key'), dbc.Badge(str(len(learning_rows)), color='primary', className='status-chip')], className='config-row'),
                ], className='config-grid'),
                dcc.Link(html.Div([html.Div('Open Autonomous Ops', className='quick-action-title'), html.Div('Run the AI control tower and review grouped incidents, drift, and freshness risk.', className='quick-action-copy')], className='quick-action-card'), href='/autonomous-ops'),
            ], className='surface-card mt-3 fade-in')
        except Exception:
            autonomy_panel = html.Div()

        next_steps = html.Div([
            ai_insights_panel,
            autonomy_panel,
            html.Div([
                html.Div('Recommended next actions', className='card-title-sm'),
                html.Div('Move quickly from issue detection to action.', className='card-copy mb-3'),
                html.Div([
                    dcc.Link(html.Div([html.Div('Design coverage', className='quick-action-title'), html.Div('Profile a new table or regenerate a rules pack.', className='quick-action-copy')], className='quick-action-card'), href='/onboard'),
                    dcc.Link(html.Div([html.Div('Investigate trends', className='quick-action-title'), html.Div('Slice quality history by rule or table.', className='quick-action-copy')], className='quick-action-card'), href='/trends'),
                    dcc.Link(html.Div([html.Div('Run validation now', className='quick-action-title'), html.Div('Trigger a manual run against selected mappings or tables.', className='quick-action-copy')], className='quick-action-card'), href='/run-rules'),
                    dcc.Link(html.Div([html.Div('Autonomous Ops', className='quick-action-title'), html.Div('Let AI cluster incidents, freshness risk, and learned rule tuning recommendations.', className='quick-action-copy')], className='quick-action-card'), href='/autonomous-ops'),
                ], className='quick-action-grid'),
            ], className='surface-card mt-3')
        ], className='fade-in')
        return overview, next_steps
    @app.callback(
        Output('home-active-runs-toast-area', 'children'),
        Input('home-active-runs-interval', 'n_intervals'),
        Input('url', 'pathname'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def show_active_run_popups(_n, pathname, token, warehouse_id):
        if pathname != '/':
            return html.Div()   

        t = token or DB_TOKEN_ENV or ''
        wid = warehouse_id or ''
        runs_df = run_history(t, wid)   

        if runs_df.empty:
            return html.Div()   

        active_df = runs_df[runs_df['status'].astype(str).isin(['queued', 'pending_execute', 'running', 'in_progress'])].head(3)
        if active_df.empty:
            return html.Div()   

        toasts = []
        for _, row in active_df.iterrows():
            run_id = str(row.get("run_id") or "")
            try:
                sync_workflow_run_status(t, wid, run_id)
            except Exception:
                pass    

            status = str(row.get("status") or "queued").lower()
            if status in {"running", "in_progress"}:
                prog, color = 70, "info"
            else:
                prog, color = 25, "warning" 

            toasts.append(
                dbc.Toast(
                    [
                        html.Div(f"Run {run_id[:12]}…", className="fw-semibold mb-1"),
                        html.Div(f"{row.get('run_mode', '')} · {row.get('compute_mode', '')}", className="small text-muted mb-2"),
                        dbc.Progress(
                            value=prog,
                            color=color,
                            striped=True,
                            animated=True,
                            style={"height": "8px"},
                        ),
                    ],
                    header=f"Active job: {status.replace('_', ' ').title()}",
                    is_open=True,
                    dismissable=False,
                    style={"position": "fixed", "top": 20, "right": 20, "width": "360px", "zIndex": 9999, "marginBottom": "12px"},
                )
            )   

        return html.Div(toasts)