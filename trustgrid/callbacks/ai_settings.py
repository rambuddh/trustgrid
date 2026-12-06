import sys

from trustgrid.callbacks.common import *
from trustgrid.services.runtime_secret_service import alias_ref, register_secret, resolve_runtime_value


def register_callbacks(app):
    print("[ai_settings] register_callbacks INVOKED", file=sys.stderr, flush=True)
    @app.callback(
        Output("admin-dbx-ai-config-panel", "children"),
        Input("admin-dbx-ai-mode-dropdown", "value"),
        State("session-ai-gateway-url", "data"),
        State("session-ai-gateway-model", "data"),
        State("session-token", "data"),
    )
    def render_ai_access_panel(mode, session_gateway_url, session_gateway_model, token):
        print(f"[render_ai_access_panel] FIRED mode={mode}", file=sys.stderr, flush=True)
        serving_options = []
        resolved_token = resolve_runtime_value(token or "", fallback=token or "") or DB_TOKEN_ENV or ""
        resolved_gateway_url = resolve_runtime_value(
            session_gateway_url or "",
            fallback=session_gateway_url or DATABRICKS_AI_GATEWAY_URL,
        ) or DATABRICKS_AI_GATEWAY_URL
        resolved_gateway_model = resolve_runtime_value(
            session_gateway_model or "",
            fallback=session_gateway_model or DATABRICKS_AI_GATEWAY_MODEL,
        ) or DATABRICKS_AI_GATEWAY_MODEL
        if (mode or "serving_endpoint") == "serving_endpoint":
            serving_options = list_serving_endpoints(resolved_token)
        return ai_access_config_card(
            mode=mode or "serving_endpoint",
            serving_options=serving_options,
            gateway_url=resolved_gateway_url,
            gateway_model=resolved_gateway_model,
        )
    @app.callback(
        Output("session-ai-provider", "data"),
        Output("session-ai-databricks-mode", "data"),
        Output("session-ai-serving-endpoint", "data"),
        Output("session-ai-gateway-url", "data"),
        Output("session-ai-gateway-model", "data"),
        Input("admin-save-ai-settings-btn", "n_clicks"),
        State("admin-ai-provider-dropdown", "value"),
        State("admin-dbx-ai-mode-dropdown", "value"),
        State("admin-dbx-serving-endpoint-dropdown", "value"),
        State("admin-dbx-gateway-url-input", "value"),
        State("admin-dbx-gateway-model-input", "value"),
        prevent_initial_call=True,
    )
    def save_ai_settings(n_clicks, provider, dbx_mode, serving_endpoint, gateway_url, gateway_model):
        import traceback
        print(f"[save_ai_settings] STORES FIRED click={n_clicks} provider={provider} "
              f"mode={dbx_mode} gw_url={(gateway_url or '')[:40]} gw_model={gateway_model}",
              file=sys.stderr, flush=True)
        if not n_clicks:
            return no_update, no_update, no_update, no_update, no_update
        try:
            result = _save_ai_settings_inner(provider, dbx_mode, serving_endpoint,
                                             gateway_url, gateway_model)
            # _save_ai_settings_inner returns 6-tuple (5 stores + alert) for legacy
            # compatibility; we only emit the 5 store values from this callback.
            return tuple(result[:5])
        except Exception as exc:
            print(f"[save_ai_settings] STORES EXC {type(exc).__name__}: {exc}\n{traceback.format_exc()}",
                  file=sys.stderr, flush=True)
            return no_update, no_update, no_update, no_update, no_update

    # ── Separate callback writes the user-facing alert into admin-ai-config-msg
    # with allow_duplicate=True to share the target with validate_ai_settings.
    @app.callback(
        Output("admin-ai-config-msg", "children"),
        Input("admin-save-ai-settings-btn", "n_clicks"),
        State("admin-ai-provider-dropdown", "value"),
        State("admin-dbx-ai-mode-dropdown", "value"),
        State("admin-dbx-serving-endpoint-dropdown", "value"),
        State("admin-dbx-gateway-url-input", "value"),
        State("admin-dbx-gateway-model-input", "value"),
        prevent_initial_call=True,
    )
    def save_ai_settings_msg(n_clicks, provider, dbx_mode, serving_endpoint, gateway_url, gateway_model):
        import traceback
        print(f"[save_ai_settings_msg] MSG FIRED click={n_clicks} mode={dbx_mode}",
              file=sys.stderr, flush=True)
        if not n_clicks:
            return no_update
        try:
            result = _save_ai_settings_inner(provider, dbx_mode, serving_endpoint,
                                             gateway_url, gateway_model)
            return result[5]  # the dbc.Alert
        except Exception as exc:
            print(f"[save_ai_settings_msg] EXC {type(exc).__name__}: {exc}\n{traceback.format_exc()}",
                  file=sys.stderr, flush=True)
            return dbc.Alert(f"Save failed: {type(exc).__name__}: {exc}", color="danger")

    def _save_ai_settings_inner(provider, dbx_mode, serving_endpoint, gateway_url, gateway_model):
        provider = provider or "databricks"
        dbx_mode = dbx_mode or DATABRICKS_AI_MODE or "serving_endpoint"
        serving_endpoint = (serving_endpoint or "").strip()
        gateway_url = (gateway_url or "").strip().rstrip("/")
        gateway_model = (gateway_model or "").strip()

        if provider == "databricks":
            if dbx_mode == "serving_endpoint":
                ep = serving_endpoint or DATABRICKS_MODEL_ENDPOINT
                if not ep:
                    return no_update, no_update, no_update, no_update, no_update, dbc.Alert(
                        "Select a serving endpoint — or switch mode to AI Gateway if you are using the gateway.",
                        color="warning",
                    )
                register_secret(
                    "serving_endpoint",
                    ep,
                    secret_type="endpoint",
                    source="session",
                    description="Databricks serving endpoint",
                )
                serving_ref = alias_ref("serving_endpoint")
                gateway_url_ref = gateway_url or DATABRICKS_AI_GATEWAY_URL or ""
                gateway_model_ref = gateway_model or DATABRICKS_AI_GATEWAY_MODEL or ""
            elif dbx_mode == "ai_gateway":
                gw = gateway_url or DATABRICKS_AI_GATEWAY_URL
                gm = gateway_model or DATABRICKS_AI_GATEWAY_MODEL
                if not gw:
                    return no_update, no_update, no_update, no_update, no_update, dbc.Alert(
                        "Enter the AI Gateway base URL.",
                        color="warning",
                    )
                if not gm:
                    return no_update, no_update, no_update, no_update, no_update, dbc.Alert(
                        "Enter the AI Gateway model / endpoint name.",
                        color="warning",
                    )
                register_secret(
                    "ai_gateway_url",
                    gw,
                    secret_type="endpoint",
                    source="session",
                    description="Databricks AI gateway URL",
                )
                register_secret(
                    "ai_gateway_model",
                    gm,
                    secret_type="model",
                    source="session",
                    description="Databricks AI gateway model",
                )
                serving_ref = serving_endpoint or DATABRICKS_MODEL_ENDPOINT or ""
                gateway_url_ref = alias_ref("ai_gateway_url")
                gateway_model_ref = alias_ref("ai_gateway_model")
            else:
                serving_ref = serving_endpoint or DATABRICKS_MODEL_ENDPOINT or ""
                gateway_url_ref = gateway_url or DATABRICKS_AI_GATEWAY_URL or ""
                gateway_model_ref = gateway_model or DATABRICKS_AI_GATEWAY_MODEL or ""
        else:
            serving_ref = serving_endpoint
            gateway_url_ref = gateway_url
            gateway_model_ref = gateway_model

        return (
            provider,
            dbx_mode,
            serving_ref,
            gateway_url_ref,
            gateway_model_ref,
            dbc.Alert("AI settings saved for this session using runtime defaults/aliases only.", color="success"),
        )
    @app.callback(
        Output("admin-ai-config-msg", "children", allow_duplicate=True),
        Input("admin-validate-ai-settings-btn", "n_clicks"),
        # Session stores (populated after "Save AI Settings")
        State("session-ai-provider", "data"),
        State("session-ai-databricks-mode", "data"),
        State("session-ai-serving-endpoint", "data"),
        State("session-ai-gateway-url", "data"),
        State("session-ai-gateway-model", "data"),
        State("session-token", "data"),
        # Current UI form values — used when session store is not yet saved
        State("admin-ai-provider-dropdown", "value"),
        State("admin-dbx-ai-mode-dropdown", "value"),
        State("admin-dbx-serving-endpoint-dropdown", "value"),
        State("admin-dbx-gateway-url-input", "value"),
        State("admin-dbx-gateway-model-input", "value"),
        prevent_initial_call=True,
    )
    def validate_ai_settings(
        n_clicks,
        s_provider, s_mode, s_endpoint, s_gw_url, s_gw_model, s_token,
        ui_provider, ui_mode, ui_endpoint, ui_gw_url, ui_gw_model,
    ):
        import sys, traceback
        print(f"[validate_ai_settings] FIRED click={n_clicks} "
              f"s_mode={s_mode} ui_mode={ui_mode} "
              f"s_gw={(s_gw_url or '')[:40]} ui_gw={(ui_gw_url or '')[:40]}",
              file=sys.stderr, flush=True)
        if not n_clicks:
            return dbc.Alert("Click event not registered (n_clicks=0). "
                             "Reopen modal and click again.", color="warning")
        try:
            return _validate_ai_settings_inner(
                s_provider, s_mode, s_endpoint, s_gw_url, s_gw_model, s_token,
                ui_provider, ui_mode, ui_endpoint, ui_gw_url, ui_gw_model,
            )
        except Exception as exc:
            tb = traceback.format_exc()
            print(f"[validate_ai_settings] EXC {type(exc).__name__}: {exc}\n{tb}",
                  file=sys.stderr, flush=True)
            return dbc.Alert(f"Validation crashed: {type(exc).__name__}: {exc}",
                             color="danger")

    def _validate_ai_settings_inner(
        s_provider, s_mode, s_endpoint, s_gw_url, s_gw_model, s_token,
        ui_provider, ui_mode, ui_endpoint, ui_gw_url, ui_gw_model,
    ):
        from trustgrid.tg_ai import call_ai

        # Prefer session store value; fall back to current UI form value; then env/yaml
        provider = (s_provider or ui_provider or "databricks").strip()
        dbx_mode = (s_mode or ui_mode or DATABRICKS_AI_MODE or "serving_endpoint").strip()
        token = resolve_runtime_value((s_token or "").strip(), fallback=(s_token or "").strip()) or (DB_TOKEN_ENV or "").strip()
        gw_url = resolve_runtime_value(
            (s_gw_url or ui_gw_url or "").strip(),
            fallback=(s_gw_url or ui_gw_url or DATABRICKS_AI_GATEWAY_URL or "").strip(),
        ).rstrip("/")
        gw_model = resolve_runtime_value(
            (s_gw_model or ui_gw_model or "").strip(),
            fallback=(s_gw_model or ui_gw_model or DATABRICKS_AI_GATEWAY_MODEL or "").strip(),
        )
        endpoint = resolve_runtime_value(
            (s_endpoint or ui_endpoint or "").strip(),
            fallback=(s_endpoint or ui_endpoint or DATABRICKS_MODEL_ENDPOINT or "").strip(),
        )

        if not token and provider == "databricks":
            return dbc.Alert(
                "No Databricks token found — paste your PAT in the Token section above and save it first.",
                color="warning",
            )

        if provider == "databricks" and dbx_mode == "ai_gateway":
            if not gw_url:
                return dbc.Alert("AI Gateway URL is required. Enter it in the AI Gateway fields above.", color="warning")
            if not gw_model:
                return dbc.Alert("AI Gateway model name is required. Enter it in the AI Gateway fields above.", color="warning")
            call_endpoint = gw_model
        else:
            call_endpoint = endpoint
            if provider == "databricks" and not call_endpoint:
                return dbc.Alert(
                    "No serving endpoint selected. Pick one from the dropdown or switch to AI Gateway mode.",
                    color="warning",
                )

        text = call_ai(
            prompt="Reply with exactly: OK",
            system="You are a test responder.",
            provider=provider,
            model="",
            api_key=token,
            endpoint=call_endpoint,
            databricks_mode=dbx_mode,
            gateway_url=gw_url,
        )

        if str(text).strip().upper().startswith("OK"):
            return dbc.Alert("AI access validated successfully.", color="success")

        return dbc.Alert(f"Validation response: {text}", color="warning")
    @app.callback(
        Output("admin-dbx-ai-config-panel", "children", allow_duplicate=True),
        Input("admin-fetch-serving-endpoints-btn", "n_clicks"),
        State("admin-dbx-ai-mode-dropdown", "value"),
        State("session-ai-gateway-url", "data"),
        State("session-ai-gateway-model", "data"),
        State("session-token", "data"),
        prevent_initial_call=True,
    )
    def refresh_serving_endpoints(_, mode, session_gateway_url, session_gateway_model, token):
        serving_options = []
        resolved_token = resolve_runtime_value(token or "", fallback=token or "") or DB_TOKEN_ENV or ""
        resolved_gateway_url = resolve_runtime_value(
            session_gateway_url or "",
            fallback=session_gateway_url or DATABRICKS_AI_GATEWAY_URL,
        ) or DATABRICKS_AI_GATEWAY_URL
        resolved_gateway_model = resolve_runtime_value(
            session_gateway_model or "",
            fallback=session_gateway_model or DATABRICKS_AI_GATEWAY_MODEL,
        ) or DATABRICKS_AI_GATEWAY_MODEL
        if (mode or "serving_endpoint") == "serving_endpoint":
            serving_options = list_serving_endpoints(resolved_token)
        return ai_access_config_card(
            mode=mode or "serving_endpoint",
            serving_options=serving_options,
            gateway_url=resolved_gateway_url,
            gateway_model=resolved_gateway_model,
        )
