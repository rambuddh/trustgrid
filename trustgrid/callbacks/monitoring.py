from trustgrid.tg_config import FAILED_RECORDS_TABLE, MONITOR_TABLE
from trustgrid.callbacks.common import *
from trustgrid.tg_rules import bootstrap_tables


def register_callbacks(app):
    # -------------------------------------------------------------------
    # 1. Main monitoring table + KPIs
    # -------------------------------------------------------------------
    @app.callback(
        Output('monitoring-overview-panel', 'children'),
        Output('monitoring-table-panel', 'children'),
        Output('monitoring-failed-records-panel', 'children'),
        Input('url', 'pathname'),
        Input('monitoring-refresh-btn', 'n_clicks'),
        Input('monitor-tabs', 'active_tab'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
    )
    def load_monitoring(pathname, _refresh, monitor_tab, token, warehouse_id):
        if pathname == '/monitoring':
            pass  # direct route
        elif pathname in ('/monitor', '/') and monitor_tab == 'tab-monitoring':
            pass  # via monitor merged surface tab
        else:
            return no_update, no_update, no_update
        t = token or DB_TOKEN_ENV or ''
        bootstrap_tables(t, warehouse_id or '')

        # Run migration to add any missing columns to existing Delta tables
        try:
            from trustgrid.migration import migrate_table
            migrate_table(MONITOR_TABLE, t, warehouse_id or '')
            migrate_table(FAILED_RECORDS_TABLE, t, warehouse_id or '')
        except Exception:
            pass  # Migration is best-effort; don't block monitoring load

        # Use a safe query that handles missing columns gracefully
        try:
            # First try the full column set
            df = qry(
                f"SELECT * FROM {MONITOR_TABLE} ORDER BY added_at DESC",
                t, warehouse_id or '',
            )
        except Exception as exc:
            return html.Div(), db_error_page('Monitoring', exc), html.Div()
        if df.empty:
            return html.Div(), empty_state('No monitored tables yet', 'Onboard a table and choose an activation mode to start monitoring.'), html.Div()

        # Backward-compatible column handling
        if 'table_fqn' not in df.columns:
            df['table_fqn'] = df.get('table_name', '')

        if 'display_name' not in df.columns:
            df['display_name'] = df.get('table_name', '')
        else:
            df['display_name'] = df['display_name'].fillna(df.get('table_name', ''))
            blank_mask = df['display_name'].astype(str).str.strip() == ''
            if blank_mask.any():
                df.loc[blank_mask, 'display_name'] = df.loc[blank_mask, 'table_name'] if 'table_name' in df.columns else ''

        # Safe defaults for columns that may not exist yet
        for col, default in [('is_monitored', True), ('trigger_mode', ''), ('activation_mode', ''),
                             ('active_rule_count', 0), ('criticality', 'medium'), ('run_strategy', 'hybrid')]:
            if col not in df.columns:
                df[col] = default

        # Recompute active rule counts from current active mappings so stale monitored_tables values do not show zero
        try:
            from trustgrid.tg_rules import map_list
            maps_df = map_list(t, warehouse_id=warehouse_id or '')
            if not maps_df.empty and 'table_fqn' in maps_df.columns:
                active_maps = maps_df[maps_df.get('effective_status', '').astype(str) == 'active'].copy()
                if not active_maps.empty:
                    active_counts = active_maps.groupby('table_fqn')['rule_id'].nunique().to_dict()
                    df['active_rule_count'] = df['table_fqn'].map(active_counts).fillna(0).astype(int)
        except Exception:
            pass

        total = len(df)
        active = int(df['is_monitored'].fillna(False).astype(bool).sum()) if 'is_monitored' in df else total
        delta_count = int((df.get('trigger_mode', '').fillna('') == 'delta_version').sum()) if 'trigger_mode' in df else 0
        selective_count = int((df.get('activation_mode', '').fillna('') == 'selective').sum()) if 'activation_mode' in df else 0

        overview = dbc.Row([
            dbc.Col(kpi_card('Monitored tables', total, '📡', 'primary'), md=3),
            dbc.Col(kpi_card('Active', active, '✅', 'success'), md=3),
            dbc.Col(kpi_card('Delta aware', delta_count, '🌀', 'secondary'), md=3),
            dbc.Col(kpi_card('Selective mode', selective_count, '🎯', 'purple'), md=3),
        ], className='g-3 mb-3')

        # Version status indicator
        if 'last_seen_version' in df.columns and 'last_processed_version' in df.columns:
            df['version_status'] = df.apply(
                lambda r: '✅ Current' if (r.get('last_seen_version') is not None and r.get('last_processed_version') is not None and int(r.get('last_seen_version', -1) or -1) <= int(r.get('last_processed_version', -2) or -2)) else '🔄 Pending' if r.get('last_seen_version') is not None else '—',
                axis=1,
            )
        else:
            df['version_status'] = '—'

        columns = [c for c in [
            'display_name', 'table_name', 'trigger_mode', 'activation_mode',
            'active_rule_count', 'version_status', 'last_seen_version',
            'last_processed_version', 'criticality',
        ] if c in df.columns]
        tbl = dash_table.DataTable(
            id='monitoring-table',
            data=df[columns].fillna('').to_dict('records'),
            columns=[{'name': c.replace('_', ' ').title(), 'id': c} for c in columns],
            row_selectable='multi',
            selected_rows=[],
            active_cell=None,
            style_table={'overflowX': 'auto'},
            style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700', 'border': '1px solid #E2E8F0'},
            style_cell={'backgroundColor': '#FFFFFF', 'color': '#334155', 'border': '1px solid #F1F5F9', 'fontSize': '12px', 'padding': '10px 12px'},
            style_data_conditional=[
                {'if': {'row_index': 'odd'}, 'backgroundColor': '#F8FAFC'},
                {'if': {'filter_query': '{trigger_mode} = delta_version'}, 'backgroundColor': '#F0FDF4'},
            ],
            page_size=12,
        )
        failures_panel = html.Div()
        try:
            failures_df = qry(f"SELECT table_fqn, rule_id, mapping_id, column_name, failure_reason, failed_row_json, created_at FROM {FAILED_RECORDS_TABLE} ORDER BY created_at DESC LIMIT 25", t, warehouse_id or '')
        except Exception:
            failures_df = None
        if failures_df is not None and not failures_df.empty:
            fail_tbl = dash_table.DataTable(
                data=failures_df.fillna('').to_dict('records'),
                columns=[{'name': c.replace('_', ' ').title(), 'id': c} for c in failures_df.columns],
                style_table={'overflowX': 'auto'},
                style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700'},
                style_cell={'fontSize': '12px', 'padding': '8px', 'whiteSpace': 'normal', 'height': 'auto'},
                page_size=8,
            )
            failures_panel = html.Div([html.Div('Recent failed records', className='card-title-sm mb-2'), fail_tbl], className='surface-card fade-in')
        return overview, html.Div([
            html.Div('Click any row to edit trigger mode. Select rows to remove from monitoring.', className='card-copy mb-2'),
            tbl,
        ], className='surface-card fade-in'), failures_panel

    # -------------------------------------------------------------------
    # 2. Click row to edit trigger mode
    # -------------------------------------------------------------------
    @app.callback(
        Output('monitoring-edit-modal', 'is_open'),
        Output('monitoring-edit-table-fqn', 'value'),
        Output('monitoring-edit-trigger-mode', 'value'),
        Input('monitoring-table', 'active_cell'),
        Input('monitoring-edit-save-btn', 'n_clicks'),
        Input('monitoring-edit-cancel-btn', 'n_clicks'),
        State('monitoring-table', 'derived_virtual_data'),
        State('monitoring-edit-table-fqn', 'value'),
        State('monitoring-edit-trigger-mode', 'value'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def edit_trigger_mode(active_cell, n_save, n_cancel, rows, edit_fqn, edit_mode, token, warehouse_id):
        import dash
        ctx = dash.callback_context
        trig = ctx.triggered[0]['prop_id'] if ctx.triggered else ''

        if 'monitoring-edit-cancel-btn' in trig:
            return False, '', 'delta_version'

        if 'monitoring-edit-save-btn' in trig and edit_fqn and edit_mode:
            from trustgrid.services.delta_trigger_service import update_trigger_mode
            update_trigger_mode(edit_fqn, edit_mode, token or DB_TOKEN_ENV or '', warehouse_id or '')
            return False, '', 'delta_version'

        if active_cell and rows:
            row = rows[active_cell.get('row', 0)]
            fqn = row.get('table_fqn', '') or row.get('table_name', '')
            current_mode = row.get('trigger_mode', 'schedule')
            return True, fqn, current_mode

        return no_update, no_update, no_update

    # -------------------------------------------------------------------
    # 3. Remove from monitoring
    # -------------------------------------------------------------------
    @app.callback(
        Output('monitoring-action-feedback', 'children'),
        Input('monitoring-remove-btn', 'n_clicks'),
        State('monitoring-table', 'derived_virtual_data'),
        State('monitoring-table', 'selected_rows'),
        State('session-token', 'data'),
        prevent_initial_call=True,
    )
    def remove_from_monitoring(_, rows, selected_rows, token):
        if not rows or not selected_rows:
            return dbc.Alert('Select one or more monitored tables first.', color='warning')
        table_names = [rows[i]['table_name'] for i in selected_rows if i < len(rows) and rows[i].get('table_name')]
        count, msg = monitoring_set_active(table_names, False, token or DB_TOKEN_ENV or '')
        return dbc.Alert(f'Removed {count} table(s) from active monitoring.' if count else msg, color='success' if count else 'danger')

    # -------------------------------------------------------------------
    # 4. Freshness analysis
    # -------------------------------------------------------------------
    @app.callback(
        Output('monitoring-freshness-panel', 'children'),
        Input('monitoring-freshness-btn', 'n_clicks'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def analyze_freshness(_, token, warehouse_id):
        from trustgrid.services.freshness_service import bulk_freshness_analysis
        t = token or DB_TOKEN_ENV or ''
        try:
            results = bulk_freshness_analysis(t, warehouse_id or '')
        except Exception as e:
            return dbc.Alert(f'Freshness analysis failed: {e}', color='danger')

        if not results:
            return dbc.Alert('No monitored tables to analyze.', color='info')

        cards = []
        for r in results[:10]:
            risk = r.get('staleness_risk', 'unknown')
            risk_color = {'high': '#DC2626', 'medium': '#D97706', 'low': '#16A34A'}.get(risk, '#94A3B8')
            cards.append(html.Div([
                html.Div([
                    html.Span(r.get('table_fqn', ''), className='fw-semibold', style={'fontSize': '13px'}),
                    dbc.Badge(risk.title(), style={'backgroundColor': risk_color, 'color': '#fff'}, className='ms-2 status-chip'),
                ]),
                html.Div([
                    html.Span(f"Refresh: {r.get('refresh_frequency', '?')}", className='me-3'),
                    html.Span(f"Window: {r.get('typical_window', '?')}", className='me-3'),
                    html.Span(f"SLA: {r.get('suggested_sla_label', '?')}"),
                ], className='card-copy mt-1', style={'fontSize': '12px'}),
                html.Div(f"Last refresh: {r.get('hours_since_refresh', '?')}h ago", className='card-copy', style={'fontSize': '11px'}),
            ], className='surface-subtle mb-2', style={'padding': '10px 12px', 'borderRadius': '12px'}))

        return html.Div([
            html.Div('Freshness SLA analysis', className='card-title-sm mb-2'),
            html.Div('AI-learned refresh patterns from DESCRIBE HISTORY. No manual SLA configuration needed.', className='card-copy mb-3'),
            *cards,
        ], className='surface-card fade-in')

    # -------------------------------------------------------------------
    # 5. Anomaly detection
    # -------------------------------------------------------------------
    @app.callback(
        Output('monitoring-anomaly-panel', 'children'),
        Input('monitoring-anomaly-btn', 'n_clicks'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def detect_anomalies(_, token, warehouse_id):
        from trustgrid.services.anomaly_service import detect_anomalies as _detect
        t = token or DB_TOKEN_ENV or ''
        try:
            anomalies = _detect(t, warehouse_id or '')
        except Exception as e:
            return dbc.Alert(f'Anomaly detection failed: {e}', color='danger')

        if not anomalies:
            return dbc.Alert('No statistical anomalies detected in the last 14 days.', color='success')

        cards = []
        for a in anomalies[:8]:
            sev = a.get('severity', 'warning')
            icon = '🔴' if sev == 'critical' else '🟡'
            cards.append(html.Div([
                html.Div([
                    html.Span(icon + ' ', style={'fontSize': '14px'}),
                    html.Span(a.get('table_fqn', ''), className='fw-semibold', style={'fontSize': '13px'}),
                    dbc.Badge(f"{a.get('z_score', 0)}σ", color='danger' if sev == 'critical' else 'warning', className='ms-2 status-chip'),
                ]),
                html.Div(a.get('message', ''), className='card-copy mt-1'),
            ], className='surface-subtle mb-2', style={'padding': '10px 12px', 'borderRadius': '12px'}))

        return html.Div([
            html.Div(f'Anomalies detected ({len(anomalies)})', className='card-title-sm mb-2'),
            html.Div('Statistical outliers based on z-score analysis of the last 14 days.', className='card-copy mb-3'),
            *cards,
        ], className='surface-card fade-in')

    # -------------------------------------------------------------------
    # 6. Activate rules callback (from onboard page — keep backward compat)
    # -------------------------------------------------------------------
    @app.callback(
        Output('onboard-generate-feedback', 'children', allow_duplicate=True),
        Input('onboard-activate-btn', 'n_clicks'),
        State('onboard-profile-store', 'data'),
        State('onboard-suggestions-store', 'data'),
        State('onboard-activation-mode', 'value'),
        State('onboard-trigger-mode', 'value'),
        State('session-token', 'data'),
        State("session-warehouse-id", "data"),
        prevent_initial_call=True,
    )
    def activate_rules(_, profile_data, suggestions, activation_mode, trigger_mode, token, warehouse_id):
        if not profile_data or not suggestions:
            return dbc.Alert('Generate a review pack before activation.', color='warning')

        if activation_mode == 'none':
            return _register_monitoring_only(profile_data, activation_mode, trigger_mode, token, warehouse_id)

        selected = [
            s for s in suggestions
            if s.get('validity_status') != 'invalid'
            and (activation_mode == 'full' or s.get('decision') in ('approve', 'review'))
        ]

        if activation_mode == 'selective':
            selected = [
                s for s in suggestions
                if s.get('decision') == 'approve' and s.get('validity_status') == 'valid'
            ]

        if not selected:
            return dbc.Alert('No valid candidate rules were eligible for activation with the current mode.', color='warning')

        t = token or DB_TOKEN_ENV or ''
        mappings = []
        created = 0
        mapping_count = 0
        profile = coerce_table_profile(profile_data)

        for s in selected:
            try:
                spec = RuleSpec(
                    name=s.get('rule_name', 'unnamed_rule'),
                    description=s.get('rule_description', ''),
                    rule_type=s.get('rule_type', 'not_null'),
                    table_fqn=profile_data['table_fqn'],
                    column_name=s.get('column_name'),
                    severity=s.get('severity', 'warning'),
                    tags=s.get('tags', []),
                    params=normalize_rule_params(s.get('rule_type', 'not_null'), s.get('params', {}), s.get('rule_expression', '')),
                    generated_by='ai',
                )
                errors = validate_rule_spec(spec, profile)
                if errors:
                    continue
                compiled = compile_rule(spec)
                compiled_expr = None
                if compiled.sql_predicate not in (None, "__AGGREGATE_UNIQUE__"):
                    compiled_expr = compiled.sql_predicate
                elif compiled.pyspark_predicate not in (None, "__AGGREGATE_UNIQUE__"):
                    compiled_expr = compiled.pyspark_predicate

                ok, rid, _created_new = br_create({
                    'rule_name': spec.name, 'rule_type': 'ml_inferred', 'category': spec.rule_type,
                    'rule_expression': compiled_expr or s.get('rule_expression', '') or 'TRUE = FALSE',
                    'rule_description': spec.description, 'severity': spec.severity,
                    'rule_source': 'ai_onboarding', 'tags': ','.join(spec.tags),
                    'confidence_score': float(s.get('confidence', s.get('confidence_score', 0.75))),
                }, t)
                if not ok:
                    continue
                created += 1
                table_parts = profile_data['table_fqn'].split('.')
                mappings.append({
                    'rule_id': rid, 'catalog_name': table_parts[0], 'schema_name': table_parts[1],
                    'table_name': table_parts[2], 'column_name': s.get('column_name') or '_table_level',
                    'notes': f"Activated from guided onboarding ({activation_mode})",
                    'override_severity': spec.severity,
                })
            except Exception as exc:
                print(f"[activate_rules] failed for suggestion {s.get('rule_name')}: {exc}")
                continue

        if mappings:
            mapping_count, _mapping_errors = map_bulk_create(mappings, t)

        monitoring_alert = _register_monitoring_only(
            profile_data, activation_mode, trigger_mode, token, warehouse_id,
            active_rule_count=len(mappings),
        )

        next_steps = html.Div([
            monitoring_alert,
            html.Div(f'Activated {created} reusable rule(s) and {mapping_count} mapping(s).', className='fw-bold mb-2'),
            html.Div('What to do next:', className='card-title-sm'),
            html.Ul([
                html.Li('Open Monitoring to confirm trigger mode and see version tracking.'),
                html.Li('Use "Analyze freshness" to see AI-detected refresh patterns.'),
                html.Li('Open Run Rules to manually execute, or let Delta-aware mode auto-trigger.'),
            ], className='pro-list'),
        ])

        return dbc.Alert(next_steps, color='success')

    # -------------------------------------------------------------------
    # 7. Delta trigger live status panel
    # Button click → actually fires check_and_trigger_delta_runs.
    # Interval tick → status display only (no run).
    # -------------------------------------------------------------------
    @app.callback(
        Output('monitoring-delta-status-panel', 'children'),
        Input('monitoring-delta-interval', 'n_intervals'),
        Input('monitoring-delta-check-btn', 'n_clicks'),
        Input('url', 'pathname'),
        State('session-token', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=False,
    )
    def refresh_delta_status(_intervals, _btn, pathname, token, warehouse_id):
        if pathname not in ('/monitoring', '/monitor', '/'):
            return no_update

        t = token or DB_TOKEN_ENV or ''
        wh = warehouse_id or ''

        import dash
        ctx = dash.callback_context
        triggered_by_btn = bool(
            ctx.triggered and 'monitoring-delta-check-btn' in ctx.triggered[0]['prop_id']
        )

        # ── When button clicked: run check_and_trigger_delta_runs ─────────────
        trigger_results_panel = None
        if triggered_by_btn:
            if not t:
                trigger_results_panel = dbc.Alert(
                    'No session token — save your Databricks PAT in Settings first.',
                    color='warning', className='mb-2',
                )
            elif not wh:
                trigger_results_panel = dbc.Alert(
                    'No SQL warehouse selected — fetch and save a warehouse in Settings first.',
                    color='warning', className='mb-2',
                )
            else:
                from trustgrid.services.delta_trigger_service import check_and_trigger_delta_runs
                try:
                    results = check_and_trigger_delta_runs(
                        token=t,
                        warehouse_id=wh,
                        execution_mode='sql_warehouse',
                    )
                except Exception as exc:
                    results = [{'action': 'error', 'message': str(exc)}]

                if results:
                    _ACTION_COLOR = {
                        'triggered': 'success', 'no_change': 'light',
                        'error': 'danger', 'skip': 'light',
                    }
                    result_rows = []
                    for r in results:
                        action = str(r.get('action') or 'skip')
                        msg = str(r.get('message') or '')
                        fqn = str(r.get('table_fqn') or '')
                        run_id = str(r.get('run_id') or '')
                        label = (
                            f"{fqn} — {msg}" if fqn else msg
                        ) + (f"  (run: {run_id})" if run_id else '')
                        result_rows.append(
                            html.Div([
                                dbc.Badge(action.replace('_', ' ').title(),
                                          color=_ACTION_COLOR.get(action, 'light'),
                                          className='me-2 status-chip'),
                                html.Span(label, style={'fontSize': '12px'}),
                            ], className='mb-1')
                        )

                    triggered_count = sum(1 for r in results if r.get('action') == 'triggered')
                    summary_color = 'success' if triggered_count else 'info'
                    summary_text = (
                        f'Triggered {triggered_count} run(s) for tables with new Delta versions.'
                        if triggered_count else
                        'All delta-watched tables are up to date — no runs triggered.'
                    )
                    trigger_results_panel = html.Div([
                        dbc.Alert(summary_text, color=summary_color, className='py-2 mb-2'),
                        html.Div(result_rows),
                    ], className='mb-3')
                else:
                    trigger_results_panel = dbc.Alert(
                        'No delta-version tables configured yet.', color='info', className='mb-2',
                    )

        # ── Always show current status table ──────────────────────────────────
        try:
            df = qry(
                f"""SELECT table_fqn,
                           coalesce(table_name, table_fqn) AS display_name,
                           trigger_mode,
                           last_seen_version,
                           last_processed_version,
                           last_operation,
                           last_event_ts,
                           last_run_at
                    FROM {MONITOR_TABLE}
                    WHERE coalesce(is_monitored, true) = true
                    ORDER BY coalesce(table_name, table_fqn)""",
                t, wh,
            )
        except Exception as exc:
            return dbc.Alert(f'Could not load trigger status: {exc}', color='warning')

        if df is None or df.empty:
            return html.Div([
                trigger_results_panel or html.Div(),
                dbc.Alert('No monitored tables configured.', color='info'),
            ])

        cards = []
        for _, row in df.iterrows():
            mode = str(row.get('trigger_mode') or 'schedule')
            fqn  = str(row.get('table_fqn') or row.get('display_name') or '')
            name = str(row.get('display_name') or fqn.split('.')[-1])

            seen      = row.get('last_seen_version')
            processed = row.get('last_processed_version')
            last_op   = str(row.get('last_operation') or '—')
            last_run  = str(row.get('last_run_at') or '—')[:19]

            is_delta = mode == 'delta_version'
            pending  = False
            if is_delta and seen is not None and processed is not None:
                try:
                    pending = int(seen) > int(processed)
                except (TypeError, ValueError):
                    pass

            if not is_delta:
                dot_color = '#94A3B8'
                status_text = mode.replace('_', ' ').title()
            elif pending:
                dot_color = '#D97706'
                status_text = f'Pending — v{seen} detected, v{processed} processed'
            else:
                dot_color = '#16A34A'
                status_text = f'Up to date — v{processed or "—"}'

            pulse_style = {
                'width': '10px', 'height': '10px', 'borderRadius': '50%',
                'backgroundColor': dot_color, 'flexShrink': 0,
                'boxShadow': f'0 0 0 3px {dot_color}33' if is_delta else 'none',
                'marginTop': '3px',
            }

            cards.append(html.Div(className='surface-subtle mb-2 d-flex gap-3 align-items-start', children=[
                html.Div(style=pulse_style),
                html.Div(style={'flex': 1}, children=[
                    html.Div(className='d-flex justify-content-between align-items-center', children=[
                        html.Span(name, style={'fontWeight': 700, 'fontSize': '13px'}),
                        dbc.Badge(
                            '🌀 Delta auto' if is_delta else mode.replace('_', ' ').title(),
                            color='success' if is_delta else 'secondary',
                            className='status-chip',
                        ),
                    ]),
                    html.Div(status_text, className='card-copy', style={'fontSize': '12px', 'marginTop': '2px'}),
                    html.Div(
                        f'Last op: {last_op}  |  Last run: {last_run}',
                        style={'fontSize': '11px', 'color': '#94A3B8', 'marginTop': '2px'},
                    ),
                ]),
            ]))

        delta_count = int((df.get('trigger_mode', '') == 'delta_version').sum())
        return html.Div([
            trigger_results_panel or html.Div(),
            html.Div(
                f'{delta_count} of {len(df)} table(s) watching for Delta changes.',
                className='card-copy mb-3',
                style={'fontSize': '12px'},
            ),
            *cards,
        ])
