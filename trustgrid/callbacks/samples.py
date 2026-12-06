from trustgrid.callbacks.common import *

def register_callbacks(app):
    @app.callback(
        Output('onboard-context', 'value'),
        Output('onboard-generation-logic', 'value'),
        Output('onboard-column-relations', 'value'),
        Output('onboard-examples', 'value'),
        Output('onboard-complex-columns', 'value'),
        Output('onboard-app-modal-shell', 'is_open', allow_duplicate=True),
        Input('onboard-use-reviewed-btn', 'n_clicks'),
        State('onboard-reviewed-description-store', 'data'),
        prevent_initial_call=True,
    )
    def apply_reviewed_description(_, reviewed):
        if not reviewed:
            return no_update, no_update, no_update, no_update, no_update, False
        return (
            reviewed.get('refined_business_context', ''),
            reviewed.get('refined_generation_logic', ''),
            reviewed.get('refined_column_relations', ''),
            reviewed.get('refined_examples', ''),
            reviewed.get('suggested_target_columns', []),
            False,
        )
    @app.callback(
        Output('onboard-sample-rules-modal-body', 'children'),
        Output('onboard-sample-rules-modal', 'is_open'),
        Input('onboard-sample-rules-btn', 'n_clicks'),
        Input('onboard-sample-rules-close-btn', 'n_clicks'),
        State('onboard-sample-rules-modal', 'is_open'),
        prevent_initial_call=True,
    )
    def toggle_sample_rules_modal(n_open, n_close, is_open):
        from dash import callback_context
        ctx = callback_context
        trig = ctx.triggered[0]['prop_id']

        if 'onboard-sample-rules-close-btn' in trig:
            return no_update, False

        sample_body = html.Div([
            html.Div('Sample table: sales.order_header', className='card-title-sm'),
            html.P('Business context: shipped orders must have shipped_date, cancelled orders must have cancelled_date, cancelled orders cannot have shipped_date, shipped_date cannot be before order_date.', className='card-copy'),
            html.P('Target columns: order_status, order_date, shipped_date, cancelled_date, total_amount', className='card-copy'),
            html.P('Column relations: shipped_date >= order_date; cancelled orders require cancelled_date; shipped and cancelled states are mutually constrained.', className='card-copy'),
            html.P('Good/bad examples: shipped order without shipped_date is bad; cancelled order with shipped_date is bad; negative total_amount is bad.', className='card-copy'),
            html.Hr(),
            html.Div('Expected generated rules', className='card-title-sm'),
            html.Ul([
                html.Li('If order_status = shipped then shipped_date must be populated.'),
                html.Li('If order_status = cancelled then cancelled_date must be populated.'),
                html.Li('shipped_date must be greater than or equal to order_date.'),
                html.Li('total_amount must be non-negative.'),
            ]),
        ])

        return sample_body, True

