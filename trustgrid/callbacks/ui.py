from dash import Input, Output, State, html, no_update
import dash_bootstrap_components as dbc


BUTTON_STEPS = {
    'onboard-load-btn': ('Loading workspace assets', ['Authenticating current session', 'Reading Unity Catalog catalogs', 'Preparing catalog dropdown values']),
    'onboard-inspect-btn': ('Inspecting selected table', ['Reading schema and metadata', 'Profiling the selected table', 'Refreshing the coverage summary panel']),
    'onboard-ai-review-btn': ('Reviewing design context with AI', ['Collecting the current table profile', 'Refining your description and data contract', 'Preparing the AI design review summary']),
    'onboard-generate-btn': ('Generating AI rules pack', ['Collecting the table profile and user context', 'Generating candidate rules', 'Validating the generated rules and preparing the review grid']),
    'onboard-activate-btn': ('Activating selected rules', ['Promoting selected suggestions', 'Creating reusable rules and mappings', 'Refreshing monitoring state']),
    'onboard-complex-generate-btn': ('Drafting complex rules', ['Collecting advanced context', 'Generating complex rule candidates', 'Validating draft rules for review']),
    'onboard-complex-save-btn': ('Saving complex rule decisions', ['Persisting chosen rules', 'Writing design-history feedback', 'Refreshing the design summary']),
    'base-rules-refresh-btn': ('Refreshing rule catalog', ['Loading rule inventory', 'Calculating mapping coverage', 'Rendering the rule table']),
    'run-rules-btn': ('Running quality checks', ['Resolving scope and execution mode', 'Dispatching the run request', 'Persisting run history and result summary']),
    'trends-refresh-btn': ('Refreshing trends', ['Loading historical metrics', 'Recomputing dashboard charts', 'Rendering updated trend tables']),
    'policy-save-btn': ('Saving execution policy', ['Validating the selected policy', 'Writing policy changes', 'Refreshing the policy table']),
}

COMPLETION_IDS = [
    'onboard-load-feedback', 'onboard-generate-feedback', 'onboard-complex-feedback',
    'base-rules-action-feedback', 'run-action-feedback', 'trends-chart-panel',
    'policy-save-feedback', 'rule-map-load-feedback'
]


def _render_steps(steps):
    return [html.Div([html.Span('•'), html.Div(step)], className='progress-step') for step in steps]


def register_callbacks(app):
    @app.callback(
        Output('ui-progress-modal', 'is_open'),
        Output('ui-progress-title', 'children'),
        Output('ui-progress-steps', 'children'),
        Output('ui-progress-interval', 'disabled'),
        Output('ui-progress-value', 'data'),
        [Input(btn_id, 'n_clicks') for btn_id in BUTTON_STEPS.keys()] + [Input(cid, 'children') for cid in COMPLETION_IDS] + [Input('url', 'pathname')],
        State('ui-progress-modal', 'is_open'),
        prevent_initial_call=True,
    )
    def manage_progress(*args):
        import dash
        ctx = dash.callback_context
        if not ctx.triggered:
            return no_update, no_update, no_update, no_update, no_update
        trigger = ctx.triggered[0]['prop_id'].split('.')[0]
        is_open = args[-1]
        if trigger in BUTTON_STEPS:
            title, steps = BUTTON_STEPS[trigger]
            return True, title, _render_steps(steps), False, 18
        if trigger == 'url':
            return False, no_update, no_update, True, 12
        if trigger in COMPLETION_IDS and is_open:
            return False, no_update, no_update, True, 100
        return no_update, no_update, no_update, no_update, no_update

    @app.callback(
        Output('ui-progress-bar', 'value'),
        Input('ui-progress-interval', 'n_intervals'),
        State('ui-progress-modal', 'is_open'),
        State('ui-progress-value', 'data'),
        prevent_initial_call=True,
    )
    def tick_progress(n_intervals, is_open, current_value):
        if not is_open:
            return current_value or 12
        value = int(current_value or 12) + 11
        if value > 91:
            value = 42
        return value
