import os
import sys
from pathlib import Path

print("[app.py] MODULE LOAD START", file=sys.stderr, flush=True)

import dash
from dash import dcc, html
import dash_bootstrap_components as dbc

print("[app.py] dash imports OK", file=sys.stderr, flush=True)

APP_ROOT = Path(__file__).resolve().parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

try:
    from trustgrid.tg_callbacks import register_callbacks
    print("[app.py] tg_callbacks import OK", file=sys.stderr, flush=True)
except Exception as _tgcb_exc:
    import traceback
    print(f"[app.py] tg_callbacks import FAIL: {type(_tgcb_exc).__name__}: {_tgcb_exc}\n"
          f"{traceback.format_exc()}", file=sys.stderr, flush=True)
    raise
from trustgrid.tg_components import sidebar
from trustgrid.tg_config import (
    get_config_status, get_runtime_config_summary, LOCAL_MODE, SEED_ON_START,
    DB_TOKEN_ENV, WAREHOUSE_ID, DATABRICKS_AI_MODE,
    DATABRICKS_MODEL_ENDPOINT, DATABRICKS_AI_GATEWAY_URL, DATABRICKS_AI_GATEWAY_MODEL,
)
print("[app.py] trustgrid config + components imports OK", file=sys.stderr, flush=True)

def build_app() -> dash.Dash:
    app = dash.Dash(
        __name__,
        suppress_callback_exceptions=True,
        external_stylesheets=[dbc.themes.BOOTSTRAP],
        title='TrustGrid',
    )
    app.index_string = f"""<!DOCTYPE html>
<html>
  <head>
    {{%metas%}}
    <title>{{%title%}}</title>
    {{%favicon%}}
    {{%css%}}
      </head>
  <body>
    {{%app_entry%}}
    <footer>
      {{%config%}}
      {{%scripts%}}
      {{%renderer%}}
    </footer>
  </body>
</html>"""
    local_banner = html.Div(
        "🧪  Local dev mode — DuckDB backend, mock Unity Catalog, seed data loaded. "
        "Set TG_LOCAL_MODE=false and configure Databricks to use production.",
        style={
            'background': 'linear-gradient(90deg, #7C3AED, #4F46E5)',
            'color': '#fff',
            'fontSize': '12px',
            'fontWeight': '600',
            'padding': '7px 20px',
            'textAlign': 'center',
            'letterSpacing': '0.01em',
            'position': 'fixed',
            'top': 0,
            'left': 0,
            'right': 0,
            'zIndex': 9999,
        },
    ) if LOCAL_MODE else None

    app.layout = html.Div([
        local_banner,
        dcc.Location(id='url', refresh=False),

        # IMPORTANT: do not preload alias refs into browser session stores
        dcc.Store(id='session-token', storage_type='session', data=''),
        dcc.Store(id='ai-config', storage_type='session', data={}),
        dcc.Store(id='session-warehouse-id', storage_type='session', data=''),
        dcc.Store(id='session-secret-aliases', storage_type='session', data=[]),
        dcc.Store(id='session-selected-table', storage_type='session', data=''),

        dcc.Store(id='session-ai-provider', storage_type='session', data='databricks'),
        dcc.Store(id='session-ai-databricks-mode', storage_type='session', data=DATABRICKS_AI_MODE),
        dcc.Store(id='session-ai-mode', storage_type='session', data=DATABRICKS_AI_MODE),
        dcc.Store(id='session-ai-serving-endpoint', storage_type='session', data=DATABRICKS_MODEL_ENDPOINT),
        dcc.Store(id='session-ai-gateway-url', storage_type='session', data=DATABRICKS_AI_GATEWAY_URL),
        dcc.Store(id='session-ai-gateway-model', storage_type='session', data=DATABRICKS_AI_GATEWAY_MODEL),
        dcc.Store(id='ui-progress-value', data=12),
        

        sidebar(),

        # Loader removed — it masked blank pages when callbacks failed silently.
        # page-content + preflight-banner-container are now top-level so the
        # routing callback's output (or its safe fallback) is always visible.
        html.Div([
            html.Div(id='preflight-banner-container'),
            html.Div(id='page-content'),
        ], className='main-shell'),

        dcc.Interval(id='ui-progress-interval', interval=700, n_intervals=0, disabled=True),

        dbc.Modal(
            [
                dbc.ModalHeader(dbc.ModalTitle(id='ui-progress-title', children='Working on it...')),
                dbc.ModalBody([
                    dbc.Progress(id='ui-progress-bar', value=12, striped=True, animated=True, className='mb-3', style={'height': '14px'}),
                    html.Div(id='ui-progress-steps', className='progress-modal-steps'),
                    html.Div('The app is still running the requested operation. This closes automatically when the response is ready.', className='progress-note'),
                ])
            ],
            id='ui-progress-modal', is_open=False, centered=True, backdrop='static', keyboard=False,
        ),
    ])

    # ── Bulletproof routing callback registered BEFORE the module loop ────
    # If any later module fails to register, this guarantees /pathname →
    # page-content still works.  Uses only dash html to avoid transitive
    # import failures.
    print("[app.py] registering inline route callback", file=sys.stderr, flush=True)

    @app.callback(
        dash.Output('page-content', 'children'),
        dash.Input('url', 'pathname'),
        prevent_initial_call=False,
    )
    def _inline_route(pathname):
        import traceback as _tb
        print(f"[inline_route] FIRED pathname={pathname!r}",
              file=sys.stderr, flush=True)
        try:
            from trustgrid.routes import resolve_page, normalize_pathname
            normalized = normalize_pathname(pathname)
            print(f"[inline_route] normalized={normalized!r}",
                  file=sys.stderr, flush=True)
            page_factory = resolve_page(normalized)
            print(f"[inline_route] factory={page_factory.__name__}",
                  file=sys.stderr, flush=True)
            rendered = page_factory()
            print(f"[inline_route] rendered type={type(rendered).__name__}",
                  file=sys.stderr, flush=True)
            if rendered is None:
                return html.Div([
                    html.H3(f"Page {normalized} returned no content."),
                    html.A("Go to Settings", href="/settings"),
                ], style={'padding': '24px'})
            return rendered
        except BaseException as exc:
            print(f"[inline_route] {pathname} -> {type(exc).__name__}: {exc}\n"
                  f"{_tb.format_exc()}", file=sys.stderr, flush=True)
            return html.Div([
                html.H3(f"Page failed to load: {pathname}",
                        style={'color': '#DC2626'}),
                html.Pre(f"{type(exc).__name__}: {exc}",
                         style={'whiteSpace': 'pre-wrap', 'fontSize': '12px',
                                'background': '#FEF2F2', 'padding': '12px',
                                'borderRadius': '8px',
                                'border': '1px solid #FCA5A5'}),
                html.A("← Go to Settings", href="/settings",
                       style={'color': '#4F46E5', 'fontWeight': '600'}),
            ], style={'padding': '24px'})

    print("[app.py] inline route registered", file=sys.stderr, flush=True)

    register_callbacks(app)

    if LOCAL_MODE:
        app.clientside_callback(
            """function() {
                document.body.classList.add('local-mode');
                return '';
            }""",
            dash.Output('url', 'search', allow_duplicate=True),
            dash.Input('url', 'pathname'),
            prevent_initial_call=True,
        )

    return app


_startup_summary_logged = False


def _initialize_runtime() -> None:
    from trustgrid.services.runtime_secret_service import preload_defaults, register_secret
    preload_defaults()
    if DB_TOKEN_ENV:
        register_secret('databricks_token', DB_TOKEN_ENV, secret_type='token', source='startup', description='Startup Databricks token')
    if WAREHOUSE_ID:
        register_secret('sql_warehouse_id', WAREHOUSE_ID, secret_type='warehouse', source='startup', description='Startup SQL warehouse id')


print("[app.py] calling build_app()", file=sys.stderr, flush=True)
app = build_app()
server = app.server
print(f"[app.py] build_app DONE callback_count={len(app.callback_map)}",
      file=sys.stderr, flush=True)
for _cb_id in list(app.callback_map.keys()):
    print(f"[callback_map] {_cb_id}", file=sys.stderr, flush=True)

# ── Flask request tracing ────────────────────────────────────────────────
# Logs every Dash callback invocation hit by the browser.  If we never see
# `_dash-update-component` here, the browser is not reaching the server →
# proxy/path-prefix problem (Databricks Apps reverse proxy, etc.).
@server.before_request
def _trace_dash_requests():
    from flask import request
    path = request.path or ''
    if path.endswith('_dash-update-component') or path.endswith('_dash-layout') \
            or path.endswith('_dash-dependencies') \
            or '_dash-component-suites' in path:
        print(f"[flask] {request.method} {path}", file=sys.stderr, flush=True)


# Manual diagnostic — hit <APP_URL>/__tg_diag in browser to inspect server state.
@server.route('/__tg_diag')
def _tg_diag():
    from flask import jsonify, request
    return jsonify({
        'callback_count': len(app.callback_map),
        'callbacks': list(app.callback_map.keys()),
        'config_url_base_pathname': app.config.url_base_pathname,
        'config_routes_pathname_prefix': app.config.routes_pathname_prefix,
        'config_requests_pathname_prefix': app.config.requests_pathname_prefix,
        'request_path': request.path,
        'request_script_root': request.script_root,
        'request_url': request.url,
        'request_base_url': request.base_url,
        'request_host': request.host,
        'forwarded_prefix': request.headers.get('X-Forwarded-Prefix'),
        'forwarded_host': request.headers.get('X-Forwarded-Host'),
        'forwarded_proto': request.headers.get('X-Forwarded-Proto'),
        'env_DATABRICKS_APP_URL': os.environ.get('DATABRICKS_APP_URL'),
        'env_DATABRICKS_APP_PORT': os.environ.get('DATABRICKS_APP_PORT'),
        'env_PORT': os.environ.get('PORT'),
        'env_DASH_REQUESTS_PATHNAME_PREFIX': os.environ.get('DASH_REQUESTS_PATHNAME_PREFIX'),
        'env_DASH_ROUTES_PATHNAME_PREFIX': os.environ.get('DASH_ROUTES_PATHNAME_PREFIX'),
    })

# Mount REST API blueprint on the underlying Flask server
try:
    from trustgrid.api.rest_api import register_rest_api
    register_rest_api(server)
except Exception as _rest_exc:  # pragma: no cover — defensive
    print(f'[startup] REST API blueprint registration skipped: {_rest_exc}')

# Opt-in autonomy scheduler (TG_AUTONOMY_INTERVAL_SECONDS>0 to enable)
try:
    from trustgrid.services.scheduler import start_background_scheduler
    start_background_scheduler(server)
except Exception as _sched_exc:  # pragma: no cover — defensive
    print(f'[startup] autonomy scheduler not started: {_sched_exc}')


def _log_startup_summary(force: bool = False) -> None:
    global _startup_summary_logged
    if _startup_summary_logged and not force:
        return
    _initialize_runtime()
    status = get_config_status()
    if LOCAL_MODE:
        print('[startup] *** LOCAL MODE — using DuckDB, no Databricks connection required ***')
        if SEED_ON_START:
            try:
                from trustgrid.local.seed_data import maybe_seed
                maybe_seed()
            except Exception as exc:
                print(f'[startup] seed skipped: {exc}')
    else:
        print('[startup] readiness:', {
            'sql_ready': status.sql_ready,
            'uc_ready': status.uc_ready,
            'monitoring_ready': status.monitoring_ready,
            'ai_ready': status.ai_ready,
        })
        print('[startup] runtime config summary:', get_runtime_config_summary())
        # Opt-in auto bootstrap of TG Delta tables
        try:
            from trustgrid.tg_config import TG_AUTO_CREATE_TABLES, TG_CATALOG, TG_SCHEMA
            if TG_AUTO_CREATE_TABLES:
                if DB_TOKEN_ENV and WAREHOUSE_ID:
                    from trustgrid.tg_rules import bootstrap_tables
                    bootstrap_tables(token=DB_TOKEN_ENV, warehouse_id=WAREHOUSE_ID)
                    print(f'[startup] trustgrid.auto_create_tables=true — bootstrap ran against {TG_CATALOG}.{TG_SCHEMA}')
                else:
                    print('[startup] trustgrid.auto_create_tables=true but no startup token/warehouse — bootstrap skipped')
            else:
                print('[startup] trustgrid.auto_create_tables=false — app will not create missing tables')
        except Exception as _boot_exc:
            print(f'[startup] table bootstrap failed: {_boot_exc}')
    _startup_summary_logged = True


_log_startup_summary()


def main():
    _log_startup_summary(force=True)
    return app


if __name__ == '__main__':
    main()
    port = int(os.environ.get('PORT', '8000'))
    debug = os.environ.get('TG_DEBUG', 'false').lower() == 'true'
    app.run(host='0.0.0.0', port=port, debug=debug)