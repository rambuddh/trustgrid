from __future__ import annotations

from pathlib import Path


def test_app_uses_external_theme_asset():
    app_text = Path('app.py').read_text()
    assert 'GLOBAL_CSS' not in app_text
    assert '<style>{GLOBAL_CSS}</style>' not in app_text
    assert Path('assets/app-theme.css').exists()


def test_cross_table_page_is_single_owner_alias():
    text = Path('trustgrid/pages/cross_table_rules.py').read_text()
    assert 'cross_table_rules_tab as layout' in text


def test_no_legacy_rule_versions_table_reference():
    code = '\n'.join(p.read_text(errors='ignore') for p in Path('trustgrid').rglob('*.py'))
    assert '{BASE_RULES_TABLE}_versions' not in code


def test_core_uses_shared_route_registry():
    text = Path('trustgrid/callbacks/core.py').read_text()
    assert ('from trustgrid.routes import requirements_for_path, resolve_page' in text) or ('from trustgrid.routes import PAGE_REQUIREMENTS, resolve_page' in text)
