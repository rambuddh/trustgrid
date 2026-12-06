from __future__ import annotations

from trustgrid.ai.providers import AIRequest, PROVIDERS, call_ai_text


class DummyProvider:
    def invoke(self, request: AIRequest) -> str:
        return f"ok::{request.provider}::{request.model}::{request.prompt}"


def test_call_ai_text_unknown_provider():
    response = call_ai_text(AIRequest(prompt='hello', provider='missing-provider'))
    assert response.startswith('ERROR: Unknown provider')


def test_call_ai_text_uses_provider_registry(monkeypatch):
    monkeypatch.setitem(PROVIDERS, 'dummy', DummyProvider())
    response = call_ai_text(AIRequest(prompt='hello', provider='dummy', model='demo'))
    assert response == 'ok::dummy::demo::hello'
