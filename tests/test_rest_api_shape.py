from __future__ import annotations

import os
from unittest.mock import patch

import pytest


flask = pytest.importorskip("flask")


def _make_app():
    from flask import Flask
    from trustgrid.api.rest_api import register_rest_api
    server = Flask(__name__)
    register_rest_api(server)
    return server


def test_health_endpoint_returns_readiness_flags():
    server = _make_app()
    client = server.test_client()
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["ok"] is True
    for key in ("sql_ready", "uc_ready", "ai_ready", "monitoring_ready", "local_mode"):
        assert key in body


def test_api_key_guard_blocks_missing_key(monkeypatch):
    monkeypatch.setenv("TG_API_KEY", "secret-123")
    server = _make_app()
    client = server.test_client()
    resp = client.get("/api/v1/health")
    assert resp.status_code == 401
    assert resp.get_json()["error"] == "unauthorized"


def test_api_key_guard_allows_correct_key(monkeypatch):
    monkeypatch.setenv("TG_API_KEY", "secret-123")
    server = _make_app()
    client = server.test_client()
    resp = client.get("/api/v1/health", headers={"X-TG-API-Key": "secret-123"})
    assert resp.status_code == 200


def test_runs_requires_scope():
    server = _make_app()
    client = server.test_client()
    resp = client.post("/api/v1/runs", json={})
    assert resp.status_code == 400
    assert "scope_required" in resp.get_json()["error"]


def test_dependency_waves_endpoint_returns_rule_ids():
    server = _make_app()
    client = server.test_client()
    rules = [{"rule_id": "a"}, {"rule_id": "b", "depends_on": ["a"]}]
    resp = client.post("/api/v1/dependency-waves", json={"rules": rules})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["ok"] is True
    assert body["rule_count"] == 2
    assert body["wave_rule_ids"] == [["a"], ["b"]]


def test_dependency_waves_cycle_returns_409():
    server = _make_app()
    client = server.test_client()
    rules = [{"rule_id": "a", "depends_on": ["b"]},
             {"rule_id": "b", "depends_on": ["a"]}]
    resp = client.post("/api/v1/dependency-waves", json={"rules": rules})
    assert resp.status_code == 409
    assert "cycle" in resp.get_json()["error"].lower()


def test_decisions_post_validates_kind():
    server = _make_app()
    client = server.test_client()
    resp = client.post("/api/v1/decisions", json={"decision_kind": "not_a_kind"})
    assert resp.status_code == 400
    assert "decision_kind" in resp.get_json()["error"]


def test_lineage_plan_empty_target_gives_empty_plan():
    server = _make_app()
    client = server.test_client()
    with patch("trustgrid.services.lineage_plan_service.generate_lineage_qa_plan",
               return_value={"target_table": "", "recommended_checks": []}):
        resp = client.get("/api/v1/lineage-plan/ ")
    assert resp.status_code == 200
