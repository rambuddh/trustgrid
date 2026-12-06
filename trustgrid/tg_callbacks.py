from __future__ import annotations

import sys

print("[tg_callbacks] MODULE LOAD START", file=sys.stderr, flush=True)

# Import each callback module independently so a single broken module doesn't
# cascade and prevent every other module (and the routing callback) from
# loading.  Failed modules are recorded and skipped at registration time.
_FAILED_IMPORTS: dict[str, BaseException] = {}


def _safe_import(name: str):
    try:
        mod = __import__(f"trustgrid.callbacks.{name}", fromlist=[name])
        print(f"[tg_callbacks] import OK {name}", file=sys.stderr, flush=True)
        return mod
    except Exception as exc:
        import traceback
        _FAILED_IMPORTS[name] = exc
        print(f"[tg_callbacks] import FAIL {name}: {type(exc).__name__}: {exc}\n{traceback.format_exc()}",
              file=sys.stderr, flush=True)
        return None


ai_settings = _safe_import("ai_settings")
anomaly_detail = _safe_import("anomaly_detail")
auto_discovery = _safe_import("auto_discovery")
bulk_tag = _safe_import("bulk_tag")
core = _safe_import("core")
explorer_scan = _safe_import("explorer_scan")
cross_table_rules = _safe_import("cross_table_rules")
failed_records = _safe_import("failed_records")
lineage_plan = _safe_import("lineage_plan")
mappings_cb = _safe_import("mappings")
operator_decisions = _safe_import("operator_decisions")
rule_packs = _safe_import("rule_packs")
rules_cb = _safe_import("rules")
run_rules = _safe_import("run_rules")
runtime_config = _safe_import("runtime_config")
settings = _safe_import("settings")
trends = _safe_import("trends")
ui = _safe_import("ui")
platform_surfaces = _safe_import("platform_surfaces")
merged_pages = _safe_import("merged_pages")

print(f"[tg_callbacks] MODULE LOAD DONE failures={list(_FAILED_IMPORTS)}",
      file=sys.stderr, flush=True)


def register_callbacks(app):
    """Register every callback module.  If any single module raises during
    registration (e.g. duplicate Output, missing component), log it and keep
    going so the rest of the app stays functional instead of going blank."""
    import sys, traceback
    print("[tg_callbacks] register_callbacks STARTED", file=sys.stderr, flush=True)
    modules = [
        ("core", core),
        ("ui", ui),
        ("settings", settings),
        ("runtime_config", runtime_config),
        ("ai_settings", ai_settings),
        ("run_rules", run_rules),
        ("platform_surfaces", platform_surfaces),
        ("merged_pages", merged_pages),
        ("cross_table_rules", cross_table_rules),
        ("failed_records", failed_records),
        ("trends", trends),
        ("rule_packs", rule_packs),
        ("operator_decisions", operator_decisions),
        ("anomaly_detail", anomaly_detail),
        ("lineage_plan", lineage_plan),
        ("rules", rules_cb),
        ("mappings", mappings_cb),
        ("bulk_tag", bulk_tag),
        ("auto_discovery", auto_discovery),
        ("explorer_scan", explorer_scan),
    ]
    failed = list(_FAILED_IMPORTS.keys())
    for name, module in modules:
        if module is None:
            print(f"[tg_callbacks] SKIP {name} (import failed)", file=sys.stderr, flush=True)
            continue
        try:
            module.register_callbacks(app)
            print(f"[tg_callbacks] OK {name}", file=sys.stderr, flush=True)
        except Exception as exc:
            failed.append(name)
            tb = traceback.format_exc()
            print(f"[tg_callbacks] FAIL {name}: {type(exc).__name__}: {exc}\n{tb}",
                  file=sys.stderr, flush=True)
    if failed:
        print(f"[tg_callbacks] DONE with {len(failed)} failure(s): {failed}",
              file=sys.stderr, flush=True)
    else:
        print("[tg_callbacks] DONE all modules registered", file=sys.stderr, flush=True)