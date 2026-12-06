from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AICallConfig:
    """Resolved AI provider configuration ready to pass to call_ai() / AI services.

    This is the single source of truth for AI call parameters. Every callback
    that touches AI should build one of these instead of manually threading
    5-6 session store values.
    """
    provider: str = 'databricks'
    model: str = ''
    api_key: str = ''          # Databricks PAT or OpenAI/Anthropic key
    endpoint: str = ''         # serving endpoint name OR gateway model name
    databricks_mode: str = ''  # 'serving_endpoint' | 'ai_gateway'
    gateway_url: str = ''      # AI Gateway base URL (only when mode = ai_gateway)

    def as_kwargs(self) -> dict:
        """Return a dict suitable for **kwarg-ing into call_ai() / service functions."""
        return {
            'provider': self.provider,
            'model': self.model,
            'api_key': self.api_key,
            'endpoint': self.endpoint,
            'databricks_mode': self.databricks_mode,
            'gateway_url': self.gateway_url,
        }


def resolve_ai_call_config(
    *,
    session_token: str = '',
    session_ai_provider: str = '',
    session_ai_databricks_mode: str = '',
    session_ai_serving_endpoint: str = '',
    session_ai_gateway_url: str = '',
    session_ai_gateway_model: str = '',
    ai_cfg: dict | None = None,
) -> AICallConfig:
    """Build a fully-resolved AICallConfig from Dash session store values.

    This centralises the gateway-vs-endpoint resolution logic so individual
    callbacks never need to do it themselves.  Usage in a callback::

        from trustgrid.services.runtime_context import resolve_ai_call_config
        cfg = resolve_ai_call_config(
            session_token=token,
            session_ai_provider=ai_provider,
            session_ai_databricks_mode=ai_databricks_mode,
            session_ai_serving_endpoint=ai_serving_endpoint,
            session_ai_gateway_url=ai_gateway_url,
            session_ai_gateway_model=ai_gateway_model,
        )
        result = call_ai(prompt, **cfg.as_kwargs())
    """
    from trustgrid.tg_config import (
        DB_TOKEN_ENV,
        DATABRICKS_AI_MODE,
        DATABRICKS_MODEL_ENDPOINT,
        DATABRICKS_AI_GATEWAY_URL,
        DATABRICKS_AI_GATEWAY_MODEL,
    )
    from trustgrid.services.runtime_secret_service import resolve_runtime_value

    cfg = ai_cfg or {}

    provider = _clean(session_ai_provider) or _clean(cfg.get('provider', '')) or 'databricks'
    mode = _clean(session_ai_databricks_mode) or _clean(cfg.get('databricks_mode', '')) or DATABRICKS_AI_MODE or 'serving_endpoint'

    raw_token = _clean(session_token) or _clean(cfg.get('api_key', ''))
    token = resolve_runtime_value(raw_token, fallback=raw_token) if raw_token else ''
    if not token:
        token = _clean(DB_TOKEN_ENV)

    serving_ep = _clean(session_ai_serving_endpoint) or _clean(cfg.get('endpoint', '')) or DATABRICKS_MODEL_ENDPOINT or ''
    gw_url = (_clean(session_ai_gateway_url) or _clean(cfg.get('gateway_url', '')) or DATABRICKS_AI_GATEWAY_URL or '').rstrip('/')
    gw_model = _clean(session_ai_gateway_model) or _clean(cfg.get('gateway_model', '')) or DATABRICKS_AI_GATEWAY_MODEL or ''

    # Resolve endpoint based on mode
    if provider == 'databricks' and mode == 'ai_gateway':
        endpoint = gw_model
    else:
        endpoint = serving_ep
        gw_url = ''  # clear gateway URL when not in gateway mode

    return AICallConfig(
        provider=provider,
        model='',
        api_key=token,
        endpoint=endpoint,
        databricks_mode=mode,
        gateway_url=gw_url,
    )


@dataclass
class RuntimeContext:
    databricks_token: str = ''
    warehouse_id: str = ''
    ai_provider: str = 'databricks'
    ai_endpoint: str = ''
    ai_gateway_url: str = ''
    ai_mode: str = ''
    slack_webhook: str = ''
    jira_base_url: str = ''
    jira_email: str = ''
    jira_api_token: str = ''


def _clean(value) -> str:
    return str(value or '').strip()


def resolve_runtime_context(
    *,
    session_token='',
    session_warehouse_id='',
    session_ai_provider='',
    session_ai_endpoint='',
    session_ai_gateway_url='',
    session_ai_mode='',
    session_slack_webhook='',
    session_jira_base_url='',
    session_jira_email='',
    session_jira_api_token='',
    env_token='',
    env_warehouse_id='',
    env_ai_provider='',
    env_ai_endpoint='',
    env_ai_gateway_url='',
    env_ai_mode='',
    env_slack_webhook='',
    env_jira_base_url='',
    env_jira_email='',
    env_jira_api_token='',
) -> RuntimeContext:
    return RuntimeContext(
        databricks_token=_clean(session_token) or _clean(env_token),
        warehouse_id=_clean(session_warehouse_id) or _clean(env_warehouse_id),
        ai_provider=_clean(session_ai_provider) or _clean(env_ai_provider) or 'databricks',
        ai_endpoint=_clean(session_ai_endpoint) or _clean(env_ai_endpoint),
        ai_gateway_url=_clean(session_ai_gateway_url) or _clean(env_ai_gateway_url),
        ai_mode=_clean(session_ai_mode) or _clean(env_ai_mode),
        slack_webhook=_clean(session_slack_webhook) or _clean(env_slack_webhook),
        jira_base_url=_clean(session_jira_base_url) or _clean(env_jira_base_url),
        jira_email=_clean(session_jira_email) or _clean(env_jira_email),
        jira_api_token=_clean(session_jira_api_token) or _clean(env_jira_api_token),
    )