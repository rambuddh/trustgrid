from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Protocol

import requests

from trustgrid.tg_config import DB_HOST, DB_TOKEN_ENV, resolve_secret

@dataclass(slots=True)
class AIRequest:
    prompt: str
    system: str = ''
    provider: str = 'anthropic'
    model: str = ''
    api_key: str = ''
    endpoint: str = ''
    databricks_mode: str = ''
    gateway_url: str = ''
    max_tokens: int = 2048

class Provider(Protocol):
    def invoke(self, request: AIRequest) -> str: ...

class AnthropicProvider:
    def invoke(self, request: AIRequest) -> str:
        import anthropic as _anthropic
        key = resolve_secret(request.api_key) if request.api_key else os.environ.get('ANTHROPIC_API_KEY', '')
        if not key:
            return 'ERROR: No Anthropic API key configured'
        client = _anthropic.Anthropic(api_key=key)
        resp = client.messages.create(
            model=request.model or 'claude-3-5-haiku-latest',
            max_tokens=request.max_tokens,
            system=request.system or 'You are TrustGrid, a data quality architect.',
            messages=[{'role': 'user', 'content': request.prompt}],
        )
        return resp.content[0].text.strip()

class OpenAIProvider:
    def invoke(self, request: AIRequest) -> str:
        import openai as _openai
        key = resolve_secret(request.api_key) if request.api_key else os.environ.get('OPENAI_API_KEY', '')
        if not key:
            return 'ERROR: No OpenAI API key configured'
        client = _openai.OpenAI(api_key=key)
        messages = []
        if request.system:
            messages.append({'role': 'system', 'content': request.system})
        messages.append({'role': 'user', 'content': request.prompt})
        resp = client.chat.completions.create(
            model=request.model or 'gpt-4o-mini', messages=messages, max_tokens=request.max_tokens
        )
        return (resp.choices[0].message.content or '').strip()

class DatabricksProvider:
    def invoke(self, request: AIRequest) -> str:
        token = resolve_secret(request.api_key) if request.api_key else ''
        if not token:
            token = resolve_secret(DB_TOKEN_ENV) if DB_TOKEN_ENV else ''

        mode = (request.databricks_mode or os.environ.get('DATABRICKS_AI_MODE', 'serving_endpoint')).strip()
        endpoint = (request.endpoint or os.environ.get('DATABRICKS_MODEL_ENDPOINT', '')).strip()
        gateway_url = (request.gateway_url or os.environ.get('DATABRICKS_AI_GATEWAY_URL', '')).strip().rstrip('/')

        if not token:
            return 'ERROR: No Databricks token configured'

        messages = []
        if str(request.system or '').strip():
            messages.append({'role': 'system', 'content': str(request.system).strip()})
        messages.append({'role': 'user', 'content': str(request.prompt or '').strip()})

        headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
        }

        if mode == 'ai_gateway':
            if not gateway_url:
                return 'ERROR: Databricks AI Gateway URL not configured'
            if not endpoint:
                return 'ERROR: Databricks AI Gateway model not configured'

            url = (
                f"{gateway_url}/chat/completions"
                if gateway_url.endswith('/mlflow/v1')
                else f"{gateway_url}/mlflow/v1/chat/completions"
            )
            payload = {
                'model': endpoint,
                'messages': messages,
                'max_tokens': int(request.max_tokens or 2048),
            }
        else:
            if not endpoint:
                return 'ERROR: Databricks serving endpoint not configured'

            host = DB_HOST if DB_HOST.startswith('http') else f'https://{DB_HOST}'
            url = f"{host}/serving-endpoints/{endpoint}/invocations"
            payload = {
                'messages': messages,
                'max_tokens': int(request.max_tokens or 2048),
            }

        try:
            r = requests.post(url, headers=headers, json=payload, timeout=60)
        except Exception as exc:
            return f'ERROR: Databricks request failed before response: {exc}'

        if not r.ok:
            body = ''
            try:
                body = r.text
            except Exception:
                body = '<no response body>'
            return f'ERROR: Databricks request failed ({r.status_code}) for {url} :: {body}'

        try:
            body = r.json()
        except Exception:
            return f'ERROR: Databricks returned non-JSON response: {r.text[:1000]}'

        return body.get('choices', [{}])[0].get('message', {}).get('content', '').strip()

PROVIDERS: dict[str, Provider] = {
    'anthropic': AnthropicProvider(),
    'openai': OpenAIProvider(),
    'databricks': DatabricksProvider(),
}

def call_ai_text(request: AIRequest) -> str:
    provider = PROVIDERS.get((request.provider or 'anthropic').strip().lower())
    if not provider:
        return 'ERROR: Unknown provider'
    try:
        return provider.invoke(request)
    except Exception as exc:
        return f'ERROR: {exc}'
