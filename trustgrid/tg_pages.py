"""Backward-compatible page exports.

Legacy callback modules still import page helpers from ``trustgrid.tg_pages``.
Keep a single lazy facade here so page/routing convergence does not break
startup while older callbacks are still being retired.
"""

from __future__ import annotations

from collections.abc import Callable

from trustgrid.routes import PAGE_ROUTES


PageFactory = Callable[..., object]


def _lazy(module_name: str, func_name: str) -> PageFactory:
    def _factory(*args, **kwargs):
        module = __import__(module_name, fromlist=[func_name])
        return getattr(module, func_name)(*args, **kwargs)
    _factory.__name__ = func_name
    return _factory


# Legacy page helpers used by older callback modules.
home_page = _lazy('trustgrid.pages.home', 'home_page')
get_started_page = _lazy('trustgrid.pages.home', 'get_started_page')
onboard_page = _lazy('trustgrid.pages.onboard', 'onboard_page')
base_rules_page = _lazy('trustgrid.pages.rules', 'base_rules_page')
mappings_page = _lazy('trustgrid.pages.mappings', 'mappings_page')
review_suggestions_page = _lazy('trustgrid.pages.review', 'review_suggestions_page')
run_rules_page = _lazy('trustgrid.pages.run_rules', 'run_rules_page')
monitoring_page = _lazy('trustgrid.pages.monitoring', 'monitoring_page')
trends_page = _lazy('trustgrid.pages.trends', 'trends_page')
settings_page = _lazy('trustgrid.pages.settings', 'settings_page')
ai_mode_page = _lazy('trustgrid.pages.ai_mode', 'ai_mode_page')
autonomous_ops_page = _lazy('trustgrid.pages.autonomous_ops', 'autonomous_ops_page')
policies_page = _lazy('trustgrid.pages.policies', 'policies_page')
failed_records_page = _lazy('trustgrid.pages.failed_records', 'layout')
cross_table_rules_page = _lazy('trustgrid.pages.cross_table_rules', 'layout')
rca_page = _lazy('trustgrid.pages.rca', 'layout')

# Shared table/component helpers.
suggestions_review_table = _lazy('trustgrid.pages.shared', 'suggestions_review_table')

# New platform pages.
control_tower_page = _lazy('trustgrid.pages.control_tower', 'control_tower_page')
explorer_page = _lazy('trustgrid.pages.explorer', 'explorer_page')
investigation_workspace_page = _lazy('trustgrid.pages.investigation_workspace', 'investigation_workspace_page')
rule_studio_page = _lazy('trustgrid.pages.rule_studio', 'rule_studio_page')
automation_center_page = _lazy('trustgrid.pages.automation_center', 'automation_center_page')

__all__ = [
    'PAGE_ROUTES',
    'home_page',
    'get_started_page',
    'onboard_page',
    'base_rules_page',
    'mappings_page',
    'review_suggestions_page',
    'run_rules_page',
    'monitoring_page',
    'trends_page',
    'settings_page',
    'ai_mode_page',
    'autonomous_ops_page',
    'policies_page',
    'failed_records_page',
    'cross_table_rules_page',
    'rca_page',
    'suggestions_review_table',
    'control_tower_page',
    'explorer_page',
    'investigation_workspace_page',
    'rule_studio_page',
    'automation_center_page',
]
