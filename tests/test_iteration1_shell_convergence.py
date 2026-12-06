from pathlib import Path

from trustgrid.tg_config import LEGACY_ROUTE_ALIASES, NAV_ITEMS
from trustgrid.tg_pages import get_started_page, home_page, settings_page, suggestions_review_table
from trustgrid.routes import HOME_PATH, normalize_pathname, requirements_for_path, resolve_page


def test_normalize_pathname_defaults_to_home():
    assert normalize_pathname(None) == HOME_PATH
    assert LEGACY_ROUTE_ALIASES == {}


def test_requirements_use_canonical_routes_only():
    assert requirements_for_path('/control-tower') == ['token', 'warehouse']
    assert requirements_for_path('/investigations') == ['token', 'warehouse']
    assert requirements_for_path('/rule-studio') == ['token', 'warehouse']


def test_resolve_page_unknown_routes_fall_back_to_home():
    assert resolve_page('/monitoring').__name__ == resolve_page('/').__name__
    assert resolve_page('/failed-records').__name__ == resolve_page('/').__name__


def test_sidebar_source_uses_primary_nav_only():
    source = Path('trustgrid/tg_components.py').read_text()
    assert "('/ai-mode', '🧠', 'AI Mode')" not in source
    assert 'for href, icon, label in NAV_ITEMS' in source
    for href, _icon, label in NAV_ITEMS:
        assert href
        assert label


def test_tg_pages_facade_exports_lazy_compatibility_helpers():
    assert callable(home_page)
    assert callable(settings_page)
    assert callable(get_started_page)
    assert callable(suggestions_review_table)
