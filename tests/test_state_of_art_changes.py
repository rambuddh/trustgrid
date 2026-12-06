"""
Tests for the state-of-the-art changes applied to TrustGrid.

Covers:
  - Unified AI config resolver (AICallConfig, resolve_ai_call_config)
  - Cross-table rules registration and routing
  - Gateway config threading
  - Investigation AI wiring
  - DEF-009 bug fix
  - Component ID completeness
"""
import inspect
import re

import pytest


# ═══════════════════════════════════════════════════════════════════════════════
# 1. AICallConfig & resolve_ai_call_config
# ═══════════════════════════════════════════════════════════════════════════════

class TestAICallConfig:
    def test_as_kwargs_returns_all_fields(self):
        from trustgrid.services.runtime_context import AICallConfig
        cfg = AICallConfig(
            provider='databricks', model='m', api_key='k',
            endpoint='ep', databricks_mode='serving_endpoint', gateway_url='gw'
        )
        kw = cfg.as_kwargs()
        assert set(kw.keys()) == {'provider', 'model', 'api_key', 'endpoint', 'databricks_mode', 'gateway_url'}

    def test_gateway_mode_endpoint_resolution(self):
        from trustgrid.services.runtime_context import AICallConfig
        cfg = AICallConfig(
            provider='databricks', endpoint='gw-model',
            databricks_mode='ai_gateway', gateway_url='https://gw.example.com'
        )
        kw = cfg.as_kwargs()
        assert kw['endpoint'] == 'gw-model'
        assert kw['gateway_url'] == 'https://gw.example.com'
        assert kw['databricks_mode'] == 'ai_gateway'

    def test_serving_endpoint_mode(self):
        from trustgrid.services.runtime_context import AICallConfig
        cfg = AICallConfig(
            provider='databricks', endpoint='my-serving-ep',
            databricks_mode='serving_endpoint', gateway_url=''
        )
        kw = cfg.as_kwargs()
        assert kw['endpoint'] == 'my-serving-ep'
        assert kw['gateway_url'] == ''

    def test_resolve_ai_call_config_gateway_mode(self):
        from trustgrid.services.runtime_context import resolve_ai_call_config
        cfg = resolve_ai_call_config(
            session_token='test-token',
            session_ai_provider='databricks',
            session_ai_databricks_mode='ai_gateway',
            session_ai_serving_endpoint='fallback-ep',
            session_ai_gateway_url='https://gw.example.com',
            session_ai_gateway_model='gateway-model-v1',
        )
        assert cfg.provider == 'databricks'
        assert cfg.databricks_mode == 'ai_gateway'
        assert cfg.endpoint == 'gateway-model-v1'  # should pick gateway model
        assert cfg.gateway_url == 'https://gw.example.com'

    def test_resolve_ai_call_config_serving_mode(self):
        from trustgrid.services.runtime_context import resolve_ai_call_config
        cfg = resolve_ai_call_config(
            session_token='test-token',
            session_ai_provider='databricks',
            session_ai_databricks_mode='serving_endpoint',
            session_ai_serving_endpoint='my-serving-ep',
            session_ai_gateway_url='https://gw.example.com',
            session_ai_gateway_model='gateway-model-v1',
        )
        assert cfg.endpoint == 'my-serving-ep'  # should pick serving endpoint
        assert cfg.gateway_url == ''  # should be cleared in serving mode

    def test_resolve_ai_call_config_openai_provider(self):
        from trustgrid.services.runtime_context import resolve_ai_call_config
        cfg = resolve_ai_call_config(
            session_token='',
            session_ai_provider='openai',
            session_ai_databricks_mode='',
            session_ai_serving_endpoint='',
            session_ai_gateway_url='',
            session_ai_gateway_model='',
            ai_cfg={'api_key': 'sk-test-key'},
        )
        assert cfg.provider == 'openai'


# ═══════════════════════════════════════════════════════════════════════════════
# 2. Cross-table rules routing and registration
# ═══════════════════════════════════════════════════════════════════════════════

class TestCrossTableRouting:
    def test_route_exists(self):
        from trustgrid.routes import PAGE_ROUTES
        assert '/cross-table-rules' in PAGE_ROUTES

    def test_route_resolves_to_base_rules_page(self):
        from trustgrid.routes import resolve_page
        factory = resolve_page('/cross-table-rules')
        assert factory is not None

    def test_nav_item_exists(self):
        from trustgrid.tg_config import NAV_ITEMS
        paths = [n[0] for n in NAV_ITEMS]
        assert '/cross-table-rules' in paths

    def test_nav_item_has_icon_and_label(self):
        from trustgrid.tg_config import NAV_ITEMS
        ct = [n for n in NAV_ITEMS if n[0] == '/cross-table-rules'][0]
        assert ct[1] == '🔗'
        assert ct[2] == 'Cross-Table Rules'


class TestCrossTableCallbacks:
    def test_callback_module_exists(self):
        from trustgrid.callbacks import cross_table_rules
        assert hasattr(cross_table_rules, 'register_callbacks')

    def test_callback_registered_in_main_registry(self):
        from trustgrid.tg_callbacks import register_callbacks
        src = inspect.getsource(register_callbacks)
        assert 'cross_table_rules' in src

    def test_generate_rules_threads_gateway_config(self):
        from trustgrid.callbacks.cross_table_rules import register_callbacks
        src = inspect.getsource(register_callbacks)
        assert 'session-ai-databricks-mode' in src
        assert 'session-ai-gateway-url' in src
        assert 'session-ai-gateway-model' in src
        assert 'resolve_ai_call_config' in src

    def test_hierarchy_toggle_callback_exists(self):
        from trustgrid.callbacks.cross_table_rules import register_callbacks
        src = inspect.getsource(register_callbacks)
        assert 'ct-hierarchy-collapse' in src
        assert 'toggle_hierarchy' in src


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Cross-table page layout completeness
# ═══════════════════════════════════════════════════════════════════════════════

class TestCrossTablePageLayout:
    def _layout_str(self):
        from trustgrid.pages.rules import cross_table_rules_tab
        return str(cross_table_rules_tab())

    def test_selection_plan_store(self):
        assert 'ct-selection-plan-store' in self._layout_str()

    def test_selection_summary(self):
        assert 'ct-selection-summary' in self._layout_str()

    def test_fk_suggestions_container(self):
        assert 'ct-fk-suggestions-container' in self._layout_str()

    def test_fk_suggestions_store(self):
        assert 'ct-fk-suggestions-store' in self._layout_str()

    def test_approve_fk_btn(self):
        assert 'ct-approve-fk-btn' in self._layout_str()

    def test_approve_fk_feedback(self):
        assert 'ct-approve-fk-feedback' in self._layout_str()

    def test_all_original_ids_still_present(self):
        s = self._layout_str()
        for rid in [
            'ct-generated-rules-store', 'ct-fk-graph-store', 'ct-catalog',
            'ct-schema', 'ct-load-btn', 'ct-tables-selector', 'ct-load-feedback',
            'ct-gp-table', 'ct-parent-table', 'ct-child-table',
            'ct-discover-fk-btn', 'ct-fk-graph-panel',
            'ct-generate-btn', 'ct-save-btn', 'ct-business-context',
            'ct-rules-table-container', 'ct-save-feedback',
            'ct-existing-rules-panel', 'ct-refresh-btn',
        ]:
            assert rid in s, f'Missing original component: {rid}'


# ═══════════════════════════════════════════════════════════════════════════════
# 4. No duplicate callback outputs between modules
# ═══════════════════════════════════════════════════════════════════════════════

class TestCallbackOutputSafety:
    def _extract_outputs(self, module_name):
        mod = __import__(module_name, fromlist=['register_callbacks'])
        src = inspect.getsource(mod.register_callbacks)
        return set(re.findall(r"Output\(['\"]([^'\"]+)['\"]", src))

    def test_no_overlap_cross_table_vs_platform_surfaces(self):
        ct = self._extract_outputs('trustgrid.callbacks.cross_table_rules')
        ps = self._extract_outputs('trustgrid.callbacks.platform_surfaces')
        overlap = ct & ps
        assert not overlap, f'Duplicate outputs: {overlap}'

    def test_no_overlap_cross_table_vs_run_rules(self):
        ct = self._extract_outputs('trustgrid.callbacks.cross_table_rules')
        rr = self._extract_outputs('trustgrid.callbacks.run_rules')
        overlap = ct & rr
        assert not overlap, f'Duplicate outputs: {overlap}'

    def test_no_overlap_cross_table_vs_settings(self):
        ct = self._extract_outputs('trustgrid.callbacks.cross_table_rules')
        st = self._extract_outputs('trustgrid.callbacks.settings')
        overlap = ct & st
        assert not overlap, f'Duplicate outputs: {overlap}'


# ═══════════════════════════════════════════════════════════════════════════════
# 5. Investigation AI wiring
# ═══════════════════════════════════════════════════════════════════════════════

class TestInvestigationAIWiring:
    def test_investigation_callback_calls_ai(self):
        from trustgrid.callbacks.platform_surfaces import register_callbacks
        src = inspect.getsource(register_callbacks)
        assert 'summarize_incident_cluster' in src

    def test_investigation_callback_has_ai_session_states(self):
        from trustgrid.callbacks.platform_surfaces import register_callbacks
        src = inspect.getsource(register_callbacks)
        # The investigation callback should read AI gateway config
        assert 'session-ai-gateway-url' in src
        assert 'session-ai-gateway-model' in src
        assert 'session-ai-databricks-mode' in src

    def test_investigation_uses_resolve_ai_call_config(self):
        from trustgrid.callbacks.platform_surfaces import register_callbacks
        src = inspect.getsource(register_callbacks)
        assert 'resolve_ai_call_config' in src


# ═══════════════════════════════════════════════════════════════════════════════
# 6. DEF-009 bug fix
# ═══════════════════════════════════════════════════════════════════════════════

class TestDEF009BugFix:
    def test_reconcile_uses_correct_variable(self):
        from trustgrid.services.execution_service import reconcile_stale_duplicate_waiting_runs
        src = inspect.getsource(reconcile_stale_duplicate_waiting_runs)
        assert 'safe_run_id = run_id' in src
        assert "run_id = '{safe_run_id}'" in src or 'run_id =' in src

    def test_no_wrong_variable_in_run_id_branch(self):
        from trustgrid.services.execution_service import reconcile_stale_duplicate_waiting_runs
        src = inspect.getsource(reconcile_stale_duplicate_waiting_runs)
        # The bug was: if run_id: safe_scope_key = scope_key.replace(...)
        # After fix: if run_id: safe_run_id = run_id.replace(...)
        lines = src.split('\n')
        in_run_id_block = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith('if run_id:'):
                in_run_id_block = True
                continue
            if in_run_id_block:
                assert 'safe_scope_key = scope_key' not in stripped, \
                    'Bug still present: run_id branch uses scope_key variable'
                break


# ═══════════════════════════════════════════════════════════════════════════════
# 7. Rule Studio unified AI helper
# ═══════════════════════════════════════════════════════════════════════════════

class TestRuleStudioAIHelper:
    def test_helper_function_exists(self):
        from trustgrid.callbacks.platform_surfaces import _build_ai_task_kwargs
        assert callable(_build_ai_task_kwargs)

    def test_helper_gateway_resolution(self):
        from trustgrid.callbacks.platform_surfaces import _build_ai_task_kwargs
        kw = _build_ai_task_kwargs(
            'token', 'databricks', 'ai_gateway',
            'serving-ep', 'https://gw.test', 'gw-model'
        )
        assert kw['ai_endpoint'] == 'gw-model'
        assert kw['ai_gateway_url'] == 'https://gw.test'
        assert kw['ai_mode'] == 'ai_gateway'
        assert kw['ai_provider'] == 'databricks'
        assert kw['provider'] == 'databricks'

    def test_helper_serving_resolution(self):
        from trustgrid.callbacks.platform_surfaces import _build_ai_task_kwargs
        kw = _build_ai_task_kwargs(
            'token', 'databricks', 'serving_endpoint',
            'my-serving-ep', '', ''
        )
        assert kw['ai_endpoint'] == 'my-serving-ep'
        assert kw['ai_gateway_url'] == ''
        assert kw['ai_mode'] == 'serving_endpoint'

    def test_rule_studio_callback_uses_helper(self):
        from trustgrid.callbacks.platform_surfaces import register_callbacks
        src = inspect.getsource(register_callbacks)
        assert '_build_ai_task_kwargs' in src
