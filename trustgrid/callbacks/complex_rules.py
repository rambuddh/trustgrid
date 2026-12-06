from trustgrid.services.ai_qa_service import rewrite_user_rule_intent, enrich_generated_rule
from trustgrid.callbacks.common import *
from trustgrid.tg_db import uc_table_tags, uc_column_tags


def register_callbacks(app):
    @app.callback(
        Output('onboard-generated-complex-rules-store', 'data'),
        Output('onboard-complex-review-modal-body', 'children'),
        Output('onboard-complex-review-modal', 'is_open'),
        Output('onboard-complex-feedback', 'children'),
        Input('onboard-complex-generate-btn', 'n_clicks'),
        State('onboard-profile-store', 'data'),
        State('onboard-complex-columns', 'value'),
        State('onboard-context', 'value'),
        State('onboard-generation-logic', 'value'),
        State('onboard-column-relations', 'value'),
        State('onboard-examples', 'value'),
        State('onboard-pk-columns', 'value'),
        State('onboard-complex-severity', 'value'),
        State('onboard-rule-history-store', 'data'),
        State('ai-config', 'data'),
        State('session-token', 'data'),
        State('session-ai-provider', 'data'),
        State('session-ai-databricks-mode', 'data'),
        State('session-ai-serving-endpoint', 'data'),
        State('session-ai-gateway-url', 'data'),
        State('session-ai-gateway-model', 'data'),
        prevent_initial_call=True,
    )
    def preview_complex_rules(_, profile_data, target_columns, business_context, generation_logic, column_relations, examples, selected_pk_columns, severity, history_data, ai_cfg, token, session_ai_provider, session_ai_mode, session_ai_serving_endpoint, session_ai_gateway_url, session_ai_gateway_model):
        if not profile_data:
            return no_update, no_update, False, dbc.Alert('Inspect a table first.', color='warning')

        profile = coerce_table_profile(profile_data)
        if selected_pk_columns:
            profile.primary_key_columns = selected_pk_columns
        cfg = ai_cfg or {}
        t = token or DB_TOKEN_ENV or ''

        # Enhance with UC Tags
        table_tags = uc_table_tags(profile.table_fqn, t)
        column_tags = uc_column_tags(profile.table_fqn, t)

        rewritten = rewrite_user_rule_intent(profile.model_dump(), business_context or '', generation_logic or '', column_relations or '', examples or '')

        generated = ai_generate_complex_rules(
            table_fqn=profile.table_fqn,
            target_columns=target_columns or [],
            business_context=(business_context or '') + '\nAI rewritten intent: ' + rewritten.get('rewritten_prompt', ''),
            generation_logic=generation_logic or '',
            column_relations=column_relations or '',
            examples=examples or '',
            prior_history=history_data or {},
            provider=session_ai_provider or cfg.get('provider', 'databricks'),
            endpoint=(session_ai_gateway_model if (session_ai_mode or '') == 'ai_gateway' else session_ai_serving_endpoint) or cfg.get('endpoint', ''),
            databricks_mode=session_ai_mode or DATABRICKS_AI_MODE,
            gateway_url=session_ai_gateway_url or DATABRICKS_AI_GATEWAY_URL,
            table_tags=table_tags,
            column_tags=column_tags,
        )

        validated_rows = []
        seen = set()
        for item in generated:
            item['severity'] = severity or item.get('severity', 'warning')
            item['session_context'] = profile.table_fqn
            item['approval_status'] = 'review'
            item['review_action'] = 'keep'
            item['review_reason'] = ''
            item['column_name'] = item.get('column_name') or ((target_columns or [None])[0])
            item = enrich_generated_rule(item, profile.model_dump())
            validated = validate_suggestion_payload(item, profile, seen)
            seen.add((str(validated.get('rule_type', '')).lower(), str(validated.get('column_name', '')).lower(), json.dumps(validated.get('params', {}) or {}, sort_keys=True)))
            if validated.get('validity_status') == 'invalid':
                validated['review_action'] = 'reject'
            validated_rows.append(validated)

        table = dash_table.DataTable(
            id='onboard-complex-review-table',
            data=validated_rows,
            columns=[
                {'name': 'Rule Name', 'id': 'rule_name'},
                {'name': 'Rule Type', 'id': 'rule_type'},
                {'name': 'Column', 'id': 'column_name'},
                {'name': 'Severity', 'id': 'severity'},
                {'name': 'Confidence', 'id': 'confidence_score'},
                {'name': 'Validity', 'id': 'validity_status'},
                {'name': 'Validation', 'id': 'validation_message'},
                {'name': 'SQL Logic', 'id': 'logic_sql'},
                {'name': 'Review Action', 'id': 'review_action', 'presentation': 'dropdown'},
                {'name': 'Review Reason', 'id': 'review_reason'},
            ],
            editable=True,
            dropdown={'review_action': {'options': [{'label': 'Keep', 'value': 'keep'}, {'label': 'Reject', 'value': 'reject'}, {'label': 'Edit', 'value': 'edit'}]}},
            style_table={'overflowX': 'auto'},
            style_header={'backgroundColor': '#EEF2FF', 'color': '#4338CA', 'fontWeight': '700', 'border': '1px solid #E2E8F0'},
            style_cell={'backgroundColor': '#FFFFFF', 'color': '#334155', 'border': '1px solid #F1F5F9', 'fontSize': '12px', 'padding': '10px 12px', 'whiteSpace': 'normal', 'height': 'auto'},
            page_size=10,
        )

        body = html.Div([
            html.Div('Generated complex rules are validated before saving. Invalid drafts are highlighted and default to Reject.', className='card-copy mb-3'),
            table,
        ])

        invalid_count = sum(1 for row in validated_rows if row.get('validity_status') == 'invalid')
        color = 'warning' if invalid_count else 'success'
        msg = f'{len(validated_rows)} complex rule draft(s) generated. {invalid_count} need changes before save.' if invalid_count else f'{len(validated_rows)} complex rule draft(s) generated for review.'
        return validated_rows, body, True, dbc.Alert(msg, color=color)

    @app.callback(
        Output('onboard-complex-feedback', 'children', allow_duplicate=True),
        Output('onboard-complex-preview-panel', 'children'),
        Output('onboard-complex-review-modal', 'is_open', allow_duplicate=True),
        Input('onboard-complex-save-btn', 'n_clicks'),
        State('onboard-complex-review-table', 'data'),
        State('onboard-profile-store', 'data'),
        State('onboard-complex-columns', 'value'),
        State('onboard-context', 'value'),
        State('onboard-generation-logic', 'value'),
        State('onboard-column-relations', 'value'),
        State('onboard-examples', 'value'),
        State('onboard-pk-columns', 'value'),
        State('onboard-reviewed-description-store', 'data'),
        State('onboard-complex-save-mode', 'value'),
        State('session-token', 'data'),
        prevent_initial_call=True,
    )
    def save_selected_complex_rules(_, reviewed_rows, profile_data, target_columns, context, generation_logic, column_relations, examples, selected_pk_columns, reviewed_description, save_mode, token):
        if not reviewed_rows or not profile_data:
            return dbc.Alert('No generated rules to save.', color='warning'), no_update, False

        t = token or DB_TOKEN_ENV or ''
        profile = coerce_table_profile(profile_data)
        if selected_pk_columns:
            profile.primary_key_columns = selected_pk_columns
        selected_rules, rejected_rules, feedback_rows = [], [], []

        for row in reviewed_rows:
            action = str(row.get('review_action', 'keep')).strip().lower()
            row['session_context'] = profile.table_fqn
            row['approval_status'] = 'review'
            if row.get('validity_status') == 'invalid' and action == 'keep':
                action = 'reject'
                row['review_reason'] = (row.get('review_reason') or 'Auto-rejected because deterministic validation failed.').strip()

            if action == 'keep':
                if save_mode == 'rules_draft':
                    br_create({
                        'rule_name': row.get('rule_name', 'custom_sql'),
                        'rule_type': 'custom_authored',
                        'category': row.get('rule_type', 'custom_sql'),
                        'rule_expression': row.get('logic_sql', '') or row.get('rule_expression', '') or row.get('params', {}).get('predicate_sql', '') or '',
                        'logic_sql': row.get('logic_sql', '') or row.get('rule_expression', '') or row.get('params', {}).get('predicate_sql', '') or '',
                        'rule_description': row.get('rule_description', ''),
                        'severity': row.get('severity', 'warning'),
                        'rule_source': 'ai_authoring',
                        'tags': '',
                        'confidence_score': float(row.get('confidence_score', 0.7) or 0.7),
                    }, t)
                else:
                    ai_save_suggestion(row, t)
                selected_rules.append(row)
            else:
                rejected_rules.append(row)
                feedback_rows.append({'rule_name': row.get('rule_name', ''), 'status': 'rejected' if action == 'reject' else 'edited', 'reason': row.get('review_reason', ''), 'generated_payload': row})

        for fb in feedback_rows:
            event = FeedbackEvent(
                table_fqn=profile.table_fqn,
                rule_name=fb['rule_name'],
                original_prompt=json.dumps({'business_context': context or '', 'generation_logic': generation_logic or '', 'column_relations': column_relations or '', 'examples': examples or ''}),
                generated_payload=fb['generated_payload'],
                final_payload={},
                status=fb['status'],
                reason=fb['reason'] or None,
            )
            qry_exec(save_feedback_event_sql('ai_feedback_memory', event), t)

        save_rule_design_history({
            'table_fqn': profile.table_fqn,
            'target_columns': target_columns or [],
            'original_context': {'business_context': context or '', 'generation_logic': generation_logic or '', 'column_relations': column_relations or '', 'examples': examples or ''},
            'reviewed_context': reviewed_description or {},
            'generated_rules': reviewed_rows,
            'selected_rules': selected_rules,
            'rejected_rules': rejected_rules,
            'feedback': feedback_rows,
            'readiness_score': int((reviewed_description or {}).get('readiness_score', 0) or 0),
        }, t)

        preview = html.Div([
            html.Div('Complex rule save summary', className='card-title-sm'),
            html.P(f'Kept {len(selected_rules)} rule(s), rejected/edited {len(rejected_rules)} rule(s).', className='card-copy'),
        ], className='surface-card fade-in')

        return dbc.Alert(f'Saved {len(selected_rules)} complex rule(s). Feedback captured for {len(rejected_rules)} item(s).', color='success'), preview, False
