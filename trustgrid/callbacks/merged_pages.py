"""trustgrid/callbacks/merged_pages.py
Tab-switch callbacks for the merged top-level pages: catalog, monitor,
investigate, discover.  Each callback lazily imports the existing page
factory for the selected sub-area so the merged page itself stays cheap
to render and avoids circular imports.

Self-contained imports (only `dash`) so any failure in a sub-page module
shows an inline error instead of blanking out the merged surface.
"""
from __future__ import annotations

import sys
import traceback

from dash import Input, Output, State, html


def _safe_render(label: str, importer):
    """Run a sub-page factory inside a guard.  Returns plain html.Div on
    failure so the surrounding tab UI never goes blank."""
    try:
        rendered = importer()
        if rendered is None:
            return html.Div(f"{label} returned no content.",
                            style={'padding': '24px', 'color': '#64748B'})
        return rendered
    except BaseException as exc:
        print(f"[merged_pages] {label} failed: {type(exc).__name__}: {exc}\n"
              f"{traceback.format_exc()}", file=sys.stderr, flush=True)
        return html.Div([
            html.H4(f"{label} failed to load",
                    style={'color': '#DC2626', 'marginBottom': '8px'}),
            html.Pre(f"{type(exc).__name__}: {exc}",
                     style={'whiteSpace': 'pre-wrap', 'fontSize': '12px',
                            'background': '#FEF2F2', 'padding': '12px',
                            'borderRadius': '8px',
                            'border': '1px solid #FCA5A5'}),
        ], style={'padding': '16px'})


def register_callbacks(app):
    print("[merged_pages] register_callbacks INVOKED",
          file=sys.stderr, flush=True)

    # ── Catalog: explorer | studio | rules | mappings | bulk-tag ─────────
    @app.callback(
        Output('catalog-tab-content', 'children'),
        Output('catalog-content-ready', 'data'),
        Input('catalog-tabs', 'active_tab'),
    )
    def switch_catalog_tab(tab):
        if tab == 'tab-explorer':
            from trustgrid.pages.explorer import explorer_page
            return _safe_render('Explorer', explorer_page), tab
        if tab == 'tab-rules':
            from trustgrid.pages.rules import base_rules_page
            return _safe_render('Rules', base_rules_page), tab
        if tab == 'tab-mappings':
            from trustgrid.pages.mappings import mappings_page
            return _safe_render('Mappings', mappings_page), tab
        if tab == 'tab-bulk-tag':
            from trustgrid.pages.bulk_tag import bulk_tag_page
            return _safe_render('Bulk Tag', bulk_tag_page), tab
        if tab == 'tab-studio':
            from trustgrid.pages.rule_studio import rule_studio_page
            return _safe_render('Rule Studio', rule_studio_page), tab
        from trustgrid.pages.explorer import explorer_page
        return _safe_render('Explorer', explorer_page), 'tab-explorer'

    # ── Monitor: control-tower | run | trends | anomalies | failed ───────
    @app.callback(
        Output('monitor-tab-content', 'children'),
        Input('monitor-tabs', 'active_tab'),
    )
    def switch_monitor_tab(tab):
        if tab == 'tab-monitoring':
            from trustgrid.pages.monitoring import monitoring_page
            return _safe_render('Monitored Tables', monitoring_page)
        if tab == 'tab-run':
            from trustgrid.pages.run_rules import run_rules_page
            return _safe_render('Run Rules', run_rules_page)
        if tab == 'tab-trends':
            from trustgrid.pages.trends import trends_page
            return _safe_render('Trends', trends_page)
        if tab == 'tab-anomalies':
            from trustgrid.pages.anomaly_detail import anomaly_detail_page
            return _safe_render('Anomalies', anomaly_detail_page)
        if tab == 'tab-failed':
            from trustgrid.pages.failed_records import layout as failed_layout
            return _safe_render('Failed Records', failed_layout)
        from trustgrid.pages.control_tower import control_tower_page
        return _safe_render('Control Tower', control_tower_page)

    # ── Investigate: cases | decisions | anomaly detail ──────────────────
    @app.callback(
        Output('investigate-tab-content', 'children'),
        Input('investigate-tabs', 'active_tab'),
    )
    def switch_investigate_tab(tab):
        if tab == 'tab-decisions':
            from trustgrid.pages.operator_decisions import operator_decisions_page
            return _safe_render('Decisions', operator_decisions_page)
        if tab == 'tab-anom-detail':
            from trustgrid.pages.anomaly_detail import anomaly_detail_page
            return _safe_render('Anomaly Detail', anomaly_detail_page)
        from trustgrid.pages.investigation_workspace import investigation_workspace_page
        return _safe_render('Investigations', investigation_workspace_page)

    # ── Discover: auto | packs ───────────────────────────────────────────
    @app.callback(
        Output('discover-tab-content', 'children'),
        Input('discover-tabs', 'active_tab'),
    )
    def switch_discover_tab(tab):
        if tab == 'tab-packs':
            from trustgrid.pages.rule_packs import rule_packs_page
            return _safe_render('Rule Packs', rule_packs_page)
        from trustgrid.pages.auto_discovery import auto_discovery_page
        return _safe_render('Auto-Discovery', auto_discovery_page)
