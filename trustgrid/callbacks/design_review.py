from trustgrid.callbacks.common import *
from trustgrid.tg_db import fetch_table_sample, uc_table_tags, uc_column_tags, uc_table_lineage, uc_column_lineage
import json


def _preview_value(value):
    if value is None:
        return None

    if isinstance(value, dict):
        try:
            return json.dumps(value, default=str)
        except Exception:
            return str(value)

    if isinstance(value, (list, tuple, set)):
        try:
            return json.dumps(list(value), default=str)
        except Exception:
            return str(value)

    if hasattr(value, "tolist") and not isinstance(value, (str, bytes)):
        try:
            return json.dumps(value.tolist(), default=str)
        except Exception:
            return str(value)

    try:
        na_result = pd.isna(value)
        if isinstance(na_result, (bool, type(True))) and na_result:
            return None
    except Exception:
        pass

    return str(value)


def _sample_rows_preview(df: pd.DataFrame) -> list[dict]:
    if df is None or df.empty:
        return []
    rows = []
    for _, row in df.head(5).iterrows():
        rows.append({k: _preview_value(v) for k, v in row.to_dict().items()})
    return rows


def register_callbacks(app):
    @app.callback(
        Output('onboard-complex-columns', 'options'),
        Input('onboard-profile-store', 'data'),
    )
    def load_onboard_complex_columns(profile_data):
        if not profile_data:
            return []
        profile = coerce_table_profile(profile_data)
        return [{'label': c.name, 'value': c.name} for c in profile.columns]

    @app.callback(
        Output('onboard-reviewed-description-store', 'data'),
        Output('onboard-rule-history-store', 'data'),
        Output('onboard-app-modal-shell-body', 'children'),
        Output('onboard-app-modal-shell', 'is_open'),
        Input('onboard-ai-review-btn', 'n_clicks'),
        State('onboard-profile-store', 'data'),
        State('onboard-context', 'value'),
        State('onboard-generation-logic', 'value'),
        State('onboard-column-relations', 'value'),
        State('onboard-examples', 'value'),
        State('ai-config', 'data'),
        State('session-token', 'data'),
        State('session-ai-provider', 'data'),
        State('session-ai-databricks-mode', 'data'),
        State('session-ai-serving-endpoint', 'data'),
        State('session-ai-gateway-url', 'data'),
        State('session-ai-gateway-model', 'data'),
        State('session-warehouse-id', 'data'),
        prevent_initial_call=True,
    )
    def review_design_context(
        _,
        profile_data,
        context,
        generation_logic,
        column_relations,
        examples,
        ai_cfg,
        token,
        session_ai_provider,
        session_ai_mode,
        session_ai_serving_endpoint,
        session_ai_gateway_url,
        session_ai_gateway_model,
        warehouse_id,
    ):
        if not profile_data:
            return no_update, no_update, dbc.Alert('Inspect a table first.', color='warning'), False

        profile = coerce_table_profile(profile_data)
        cfg = ai_cfg or {}
        t = token or DB_TOKEN_ENV or ''

        prior_df = latest_rule_design_history(profile.table_fqn, t)
        prior_history = {}
        if not prior_df.empty:
            row = prior_df.iloc[0].to_dict()
            prior_history = {
                "target_columns": row.get("target_columns_json", "[]"),
                "reviewed_context": row.get("reviewed_context_json", "{}"),
                "selected_rules": row.get("selected_rules_json", "[]"),
                "rejected_rules": row.get("rejected_rules_json", "[]"),
            }

        sample_df = fetch_table_sample(profile.table_fqn, t, warehouse_id or '', limit=5)
        sample_rows = _sample_rows_preview(sample_df)

        # Enhance with UC Tags
        table_tags = uc_table_tags(profile.table_fqn, t, warehouse_id or '')
        column_tags = uc_column_tags(profile.table_fqn, t, warehouse_id or '')

        lineage_summary = {}
        try:
            table_lineage = uc_table_lineage(profile.table_fqn, t, warehouse_id or '')
            column_lineage = uc_column_lineage(profile.table_fqn, t, warehouse_id or '')
            lineage_summary = {
                'upstream_tables': sorted(set(table_lineage.get('source_table_full_name', pd.Series(dtype=str)).dropna().astype(str).tolist()))[:10] if not table_lineage.empty else [],
                'downstream_tables': sorted(set(table_lineage.get('target_table_full_name', pd.Series(dtype=str)).dropna().astype(str).tolist()))[:10] if not table_lineage.empty else [],
                'column_lineage_samples': column_lineage.head(10).to_dict('records') if not column_lineage.empty else [],
            }
        except Exception:
            lineage_summary = {}

        reviewed = ai_review_table_description(
            profile=profile,
            business_context=context or "",
            generation_logic=generation_logic or "",
            column_relations=column_relations or "",
            examples=examples or "",
            prior_history=prior_history,
            metadata_context={
                'profile_notes': profile.notes,
                'sample_rows': sample_rows,
                'candidate_primary_keys': [c.name for c in profile.columns if getattr(c, 'likely_key', False)],
                'table_tags': table_tags,
                'column_tags': column_tags,
            },
            lineage_summary=lineage_summary,
            provider=session_ai_provider or cfg.get('provider', 'databricks'),
            model=cfg.get('model', ''),
            api_key=token or cfg.get('api_key', ''),
            endpoint=(
                session_ai_gateway_model
                if (session_ai_mode or '') == 'ai_gateway'
                else session_ai_serving_endpoint
            ) or cfg.get('endpoint', ''),
            databricks_mode=session_ai_mode or 'serving_endpoint',
            gateway_url=session_ai_gateway_url or '',
        )

        body = html.Div([
            html.Div(f"Readiness score: {reviewed.get('readiness_score', 0)} / 100", className='card-title-sm'),
            html.Div(f"Confidence label: {reviewed.get('readiness_label', 'medium').title()}", className='card-copy mb-3'),
            html.Hr(),
            html.Div('Refined business context', className='card-title-sm'),
            html.P(reviewed.get('refined_business_context', ''), className='card-copy'),
            html.Div('Refined generation logic', className='card-title-sm'),
            html.P(reviewed.get('refined_generation_logic', ''), className='card-copy'),
            html.Div('Refined column relations', className='card-title-sm'),
            html.P(reviewed.get('refined_column_relations', ''), className='card-copy'),
            html.Div('Refined examples', className='card-title-sm'),
            html.P(reviewed.get('refined_examples', ''), className='card-copy'),
            html.Div('Suggested target columns', className='card-title-sm'),
            html.P(', '.join(reviewed.get('suggested_target_columns', [])) or 'None', className='card-copy'),
            html.Div('Metadata and sample context', className='card-title-sm mt-3'),
            html.P('AI review now includes Unity Catalog profile metadata, sample records, and lineage hints when available.', className='card-copy'),
            dash_table.DataTable(
                data=sample_rows,
                columns=[{'name': c, 'id': c} for c in (list(sample_rows[0].keys()) if sample_rows else [])],
                style_table={'overflowX': 'auto'},
                style_cell={'fontSize': '12px', 'padding': '8px', 'whiteSpace': 'normal', 'height': 'auto'},
                page_size=5,
            ) if sample_rows else html.Div('No sample rows available.', className='card-copy'),
            html.Div('Lineage hints', className='card-title-sm mt-3'),
            html.P(', '.join(lineage_summary.get('upstream_tables', [])[:5]) or 'No upstream lineage returned.', className='card-copy'),
            html.Div('Strengths', className='card-title-sm mt-3'),
            html.Ul([html.Li(x) for x in reviewed.get('strengths', [])] or [html.Li('None detected')]),
            html.Div('Gaps', className='card-title-sm mt-3'),
            html.Ul([html.Li(x) for x in reviewed.get('gaps', [])] or [html.Li('None detected')]),
            html.Div('AI notes', className='card-title-sm mt-3'),
            html.P(reviewed.get('ai_notes', ''), className='card-copy'),
        ])

        return reviewed, prior_history, body, True