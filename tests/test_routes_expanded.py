from pathlib import Path


def test_routes_include_new_platform_pages():
    text = Path('trustgrid/routes.py').read_text()
    assert "'/control-tower'" in text
    assert "'/explorer'" in text
    assert "'/investigations'" in text
    assert "'/rule-studio'" in text
    assert "'/automation-center'" in text


def test_nav_items_include_new_platform_pages():
    text = Path('trustgrid/tg_config.py').read_text()
    assert "Control Tower" in text
    assert "Explorer" in text
    assert "Rule Studio" in text
    assert "Investigations" in text
    assert "Automation Center" in text


def test_legacy_aliases_removed_from_active_router():
    from trustgrid.routes import resolve_page
    assert resolve_page('/monitoring').__name__ == 'control_tower_page'
    assert resolve_page('/failed-records').__name__ == 'control_tower_page'
    assert resolve_page('/base-rules').__name__ == 'control_tower_page'
