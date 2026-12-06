from pathlib import Path

from trustgrid.services import ai_task_service as svc
from trustgrid.ai.tasks import AITaskResult
from trustgrid.services import readiness_service as rs


def test_route_requirements_for_explorer_and_rule_studio_require_warehouse():
    from trustgrid.routes import requirements_for_path

    assert requirements_for_path('/explorer') == ['token', 'warehouse']
    assert requirements_for_path('/rule-studio') == ['token', 'warehouse']


def test_execute_task_only_injects_databricks_token_for_databricks_provider(monkeypatch):
    captured = {}

    def fake_run(spec):
        captured["provider"] = spec.provider
        captured["api_key"] = spec.api_key
        return AITaskResult(task_name=spec.task_name, ok=True, raw_text='{}', parsed={}, confidence_score=0.9)

    monkeypatch.setattr(svc, 'run_ai_task', fake_run)
    monkeypatch.setattr(svc, 'record_event', lambda **kwargs: None)
    monkeypatch.setattr(svc, 'upsert_subsystem_health', lambda **kwargs: None)

    svc.execute_task('propose_rule_pack', table_fqn='main.gold.customers', profile_summary='id,email', token='db-token', ai_provider='openai')
    assert captured['provider'] == 'openai'
    assert captured['api_key'] in ('', None)

    svc.execute_task('propose_rule_pack', table_fqn='main.gold.customers', profile_summary='id,email', token='db-token', ai_provider='databricks')
    assert captured['provider'] == 'databricks'
    assert captured['api_key'] == 'db-token'


def test_compute_readiness_requires_real_openai_key(monkeypatch):
    monkeypatch.setattr(rs, 'OPENAI_API_KEY', '')
    monkeypatch.setattr(rs, 'LOCAL_MODE', False)
    monkeypatch.setattr(rs, 'describe_aliases', lambda: {'loaded_count': 0})
    monkeypatch.setattr(rs, 'resolve_runtime_value', lambda value: '')

    readiness = rs.compute_readiness(token='tok', warehouse_id='wh', ai_provider='openai')
    ai_check = next(item for item in readiness['checks'] if item['key'] == 'ai')
    assert ai_check['ready'] is False


def test_settings_callbacks_no_longer_reference_legacy_modal_ids():
    text = Path('trustgrid/callbacks/settings.py').read_text()
    assert "Output('readiness-modal'" not in text
    assert "Output('feature-modal'" not in text
    assert "Input('open-readiness-modal'" not in text
    assert "Input('open-feature-modal'" not in text
    assert 'admin-readiness-modal' in text
    assert 'admin-feature-modal' in text


def test_run_rules_preview_uses_active_compute_modes():
    text = Path('trustgrid/callbacks/run_rules.py').read_text()
    start = text.find('backend =')
    end = text.find('return html.Div([', start)
    preview_block = text[start:end]
    assert 'Workflow Job' in preview_block
    assert 'PySpark Cluster' in preview_block
    assert 'notebook_job' not in preview_block
    assert 'dedicated_compute' not in preview_block


def test_rule_studio_callback_wires_promote_button_and_persists_structured_recommendations():
    text = Path('trustgrid/callbacks/platform_surfaces.py').read_text()
    assert "Input('rule-studio-promote-pack', 'n_clicks')" in text
    assert 'persist_rule_pack_recommendations' in text
    assert 'promote_rule_pack_recommendations_by_id' in text
