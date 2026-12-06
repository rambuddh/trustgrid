from __future__ import annotations

import sys
import traceback
from collections.abc import Callable
from dataclasses import dataclass

from trustgrid.tg_config import LEGACY_ROUTE_ALIASES

PageFactory = Callable[[], object]


def _safe_fallback(path: str, exc: BaseException) -> object:
    """Always-renderable fallback when a page module / factory crashes.
    Returns plain Dash html (no external imports) so it cannot itself fail."""
    from dash import html
    print(f"[routes] fallback for {path}: {type(exc).__name__}: {exc}\n"
          f"{traceback.format_exc()}", file=sys.stderr, flush=True)
    return html.Div([
        html.H3(f"Page failed to load: {path}", style={'color': '#DC2626'}),
        html.Pre(f"{type(exc).__name__}: {exc}",
                 style={'whiteSpace': 'pre-wrap', 'fontSize': '12px',
                        'background': '#FEF2F2', 'padding': '12px',
                        'borderRadius': '8px', 'border': '1px solid #FCA5A5'}),
        html.A('← Go to Settings', href='/settings',
               style={'color': '#4F46E5', 'fontWeight': '600'}),
    ], style={'padding': '24px'})


@dataclass(frozen=True)
class RouteSpec:
    path: str
    module_name: str
    func_name: str
    requirements: tuple[str, ...] = ()
    legacy_paths: tuple[str, ...] = ()

    def factory(self) -> PageFactory:
        path = self.path
        module_name = self.module_name
        func_name = self.func_name

        def _factory():
            try:
                module = __import__(module_name, fromlist=[func_name])
                fn = getattr(module, func_name, None)
                if fn is None:
                    raise AttributeError(f"{module_name} has no attribute {func_name}")
                rendered = fn()
                # Dash refuses None children → swap with a placeholder div
                if rendered is None:
                    from dash import html
                    return html.Div(f"Page {path} returned no content.",
                                    style={'padding': '24px', 'color': '#64748B'})
                return rendered
            except BaseException as exc:
                return _safe_fallback(path, exc)
        _factory.__name__ = func_name
        return _factory


ROUTE_SPECS: tuple[RouteSpec, ...] = (
    # ── Top-level merged surfaces (post-restructure) ────────────────────────
    RouteSpec('/', 'trustgrid.pages.monitor', 'monitor_page', ('token', 'warehouse')),
    RouteSpec('/get-started', 'trustgrid.pages.home', 'get_started_page'),
    RouteSpec('/explorer', 'trustgrid.pages.explorer', 'explorer_page', ('token', 'warehouse')),
    RouteSpec('/catalog', 'trustgrid.pages.catalog', 'catalog_page', ('token', 'warehouse')),
    RouteSpec('/discover', 'trustgrid.pages.discover', 'discover_page', ('token', 'warehouse')),
    RouteSpec('/monitor', 'trustgrid.pages.monitor', 'monitor_page', ('token', 'warehouse')),
    RouteSpec('/investigate', 'trustgrid.pages.investigate', 'investigate_page', ('token', 'warehouse')),
    RouteSpec('/automation-center', 'trustgrid.pages.automation_center', 'automation_center_page', ('token', 'warehouse')),
    RouteSpec('/settings', 'trustgrid.pages.settings', 'settings_page'),
    RouteSpec('/onboard', 'trustgrid.pages.onboard', 'onboard_page', ('token', 'warehouse')),

    # ── Direct routes kept for deep-linking back into a specific tab.
    # The merged-page surfaces remain the preferred entry points; these are
    # left so that bookmarks, README docs, and external links keep working.
    RouteSpec('/control-tower', 'trustgrid.pages.control_tower', 'control_tower_page', ('token', 'warehouse')),
    RouteSpec('/run-rules', 'trustgrid.pages.run_rules', 'run_rules_page', ('token', 'warehouse')),
    RouteSpec('/trends', 'trustgrid.pages.trends', 'trends_page', ('token', 'warehouse')),
    RouteSpec('/anomalies', 'trustgrid.pages.anomaly_detail', 'anomaly_detail_page', ('token', 'warehouse')),
    RouteSpec('/failed-records', 'trustgrid.pages.failed_records', 'layout', ('token', 'warehouse')),
    RouteSpec('/investigations', 'trustgrid.pages.investigation_workspace', 'investigation_workspace_page', ('token', 'warehouse')),
    RouteSpec('/operator-decisions', 'trustgrid.pages.operator_decisions', 'operator_decisions_page', ('token', 'warehouse')),
    RouteSpec('/rule-studio', 'trustgrid.pages.rule_studio', 'rule_studio_page', ('token', 'warehouse')),
    RouteSpec('/rules', 'trustgrid.pages.rules', 'base_rules_page', ('token', 'warehouse')),
    RouteSpec('/mappings', 'trustgrid.pages.mappings', 'mappings_page', ('token', 'warehouse')),
    RouteSpec('/bulk-tag', 'trustgrid.pages.bulk_tag', 'bulk_tag_page', ('token', 'warehouse')),
    RouteSpec('/cross-table-rules', 'trustgrid.pages.rules', 'base_rules_page', ('token', 'warehouse')),
    RouteSpec('/auto-discovery', 'trustgrid.pages.auto_discovery', 'auto_discovery_page', ('token', 'warehouse')),
    RouteSpec('/rule-packs', 'trustgrid.pages.rule_packs', 'rule_packs_page', ('token', 'warehouse')),
    # ── Re-registered legacy surfaces (still used by callbacks) ──────────────
    RouteSpec('/monitoring', 'trustgrid.pages.monitoring', 'monitoring_page', ('token', 'warehouse')),
    RouteSpec('/autonomous-ops', 'trustgrid.pages.autonomous_ops', 'autonomous_ops_page', ('token', 'warehouse')),
    RouteSpec('/policies', 'trustgrid.pages.policies', 'policies_page', ('token', 'warehouse')),
    RouteSpec('/ai-mode', 'trustgrid.pages.ai_mode', 'ai_mode_page', ('token', 'warehouse')),
)


PAGE_ROUTES: dict[str, PageFactory] = {}
PAGE_REQUIREMENTS: dict[str, list[str]] = {}
CANONICAL_ROUTES: tuple[str, ...] = tuple(spec.path for spec in ROUTE_SPECS)

for spec in ROUTE_SPECS:
    factory = spec.factory()
    PAGE_ROUTES[spec.path] = factory
    PAGE_REQUIREMENTS[spec.path] = list(spec.requirements)



HOME_PATH = '/'


def normalize_pathname(pathname: str | None) -> str:
    normalized = (pathname or HOME_PATH).strip() or HOME_PATH
    return LEGACY_ROUTE_ALIASES.get(normalized, normalized)


def resolve_page(pathname: str | None):
    normalized = normalize_pathname(pathname)
    return PAGE_ROUTES.get(normalized, PAGE_ROUTES[HOME_PATH])


def requirements_for_path(pathname: str | None) -> list[str]:
    normalized = normalize_pathname(pathname)
    return list(PAGE_REQUIREMENTS.get(normalized, []))
