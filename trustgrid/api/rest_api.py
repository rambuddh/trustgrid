"""
trustgrid/api/rest_api.py
REST API blueprint exposing TrustGrid core capabilities to external
callers (Databricks Jobs, CI/CD, monitoring, internal tooling).

Registered on the underlying Flask server of the Dash app via
``register_rest_api(app.server)``.

Authentication:
  * If ``TG_API_KEY`` env var is set, every request must present
    ``X-TG-API-Key: <key>`` header.  If unset, the blueprint accepts any
    request (local dev / internal network default).
  * Workspace token and warehouse id may be supplied per-request via
    ``X-Databricks-Token`` / ``X-Databricks-Warehouse-Id`` headers, else
    the startup values from env/yaml are used.

Endpoints:
  GET  /api/v1/health                     liveness + readiness
  GET  /api/v1/rules                      list base rules
  GET  /api/v1/runs/status/{run_id}       run status
  POST /api/v1/runs                       trigger a rule run
  GET  /api/v1/packs                      list rule packs
  POST /api/v1/packs                      save new rule pack version
  GET  /api/v1/packs/{name}/diff          diff two versions (?a=1&b=2)
  GET  /api/v1/decisions                  list operator decisions
  POST /api/v1/decisions                  record operator decision
  GET  /api/v1/lineage-plan/{table}       generate lineage-driven QA plan
  POST /api/v1/dependency-waves           compute topological waves
"""
from __future__ import annotations

import os
from typing import Any

from flask import Blueprint, jsonify, request


tg_api = Blueprint("tg_api", __name__, url_prefix="/api/v1")


# ── Auth + context helpers ────────────────────────────────────────────────

def _auth_ok(req) -> bool:
    expected = (os.environ.get("TG_API_KEY") or "").strip()
    if not expected:
        return True
    supplied = (req.headers.get("X-TG-API-Key") or "").strip()
    return supplied == expected


def _ctx(req) -> dict[str, str]:
    from trustgrid.tg_config import DB_TOKEN_ENV, WAREHOUSE_ID
    return {
        "token": (req.headers.get("X-Databricks-Token") or DB_TOKEN_ENV or "").strip(),
        "warehouse_id": (req.headers.get("X-Databricks-Warehouse-Id") or WAREHOUSE_ID or "").strip(),
    }


def _err(message: str, status: int = 400, **extra: Any):
    body = {"ok": False, "error": message}
    body.update(extra)
    return jsonify(body), status


def _before_request_guard():
    # Flask blueprint-level pre-check
    if not _auth_ok(request):
        return _err("unauthorized", status=401)
    return None


tg_api.before_request(_before_request_guard)


# ── Health ────────────────────────────────────────────────────────────────

@tg_api.route("/health", methods=["GET"])
def health():
    from trustgrid.tg_config import get_config_status, LOCAL_MODE
    s = get_config_status()
    return jsonify({
        "ok": True,
        "local_mode": LOCAL_MODE,
        "sql_ready": s.sql_ready,
        "uc_ready": s.uc_ready,
        "ai_ready": s.ai_ready,
        "monitoring_ready": s.monitoring_ready,
    })


# ── Rules ─────────────────────────────────────────────────────────────────

@tg_api.route("/rules", methods=["GET"])
def list_rules():
    from trustgrid.tg_rules import br_list
    ctx = _ctx(request)
    try:
        df = br_list(ctx["token"], warehouse_id=ctx["warehouse_id"])
    except Exception as exc:
        return _err(f"rules_list_failed: {exc}", status=500)
    rows = [] if df is None or df.empty else df.to_dict(orient="records")
    return jsonify({"ok": True, "count": len(rows), "rules": rows})


# ── Runs ──────────────────────────────────────────────────────────────────

@tg_api.route("/runs", methods=["POST"])
def trigger_run():
    body = request.get_json(silent=True) or {}
    ctx = _ctx(request)
    rule_ids = list(body.get("rule_ids") or [])
    mapping_ids = list(body.get("mapping_ids") or [])
    table_fqns = list(body.get("table_fqns") or [])
    if not (rule_ids or mapping_ids or table_fqns):
        return _err("scope_required: provide rule_ids, mapping_ids, or table_fqns")
    run_mode = "rule" if rule_ids else ("mapping" if mapping_ids else "table")
    req_dict = {
        "selected_rule_ids": rule_ids,
        "selected_mapping_ids": mapping_ids,
        "selected_table_fqns": table_fqns,
        "execution_mode": str(body.get("compute_mode") or body.get("execution_mode") or "sql_warehouse"),
        "run_mode": str(body.get("run_mode") or run_mode),
        "actor": str(body.get("actor") or "rest_api"),
    }
    try:
        from trustgrid.services.execution_service import execute_request
        from trustgrid.execution.planner import compute_rule_dependency_waves
        result = execute_request(ctx["token"], ctx["warehouse_id"], req_dict)
        wave_plan = compute_rule_dependency_waves(ctx["token"], ctx["warehouse_id"], rule_ids)
        if isinstance(result, dict):
            result.setdefault("plan", {})["dependency_waves"] = wave_plan.get("wave_rule_ids", [])
            if wave_plan.get("cycle"):
                result.setdefault("warnings", []).append(f"dependency_cycle: {wave_plan['cycle']}")
    except Exception as exc:
        return _err(f"run_trigger_failed: {exc}", status=500)
    return jsonify({"ok": True, "result": result})


@tg_api.route("/autonomy/scheduler", methods=["GET"])
def autonomy_scheduler_status():
    try:
        from trustgrid.services.scheduler import scheduler_status
        return jsonify({"ok": True, "scheduler": scheduler_status()})
    except Exception as exc:
        return _err(f"scheduler_status_failed: {exc}", status=500)


@tg_api.route("/autonomy/cycle", methods=["POST"])
def autonomy_cycle():
    """Run one autonomy policy-evaluation cycle.  Intended for scheduler /
    Databricks Job cron invocation.  Returns the cycle summary."""
    ctx = _ctx(request)
    body = request.get_json(silent=True) or {}
    dry_run = bool(body.get("dry_run", True))
    try:
        from trustgrid.services.autonomous_engine import run_autonomy_cycle
        summary = run_autonomy_cycle(ctx["token"], ctx["warehouse_id"], dry_run=dry_run)
    except TypeError:
        # Older signature without dry_run
        from trustgrid.services.autonomous_engine import run_autonomy_cycle
        summary = run_autonomy_cycle(ctx["token"], ctx["warehouse_id"])
    except Exception as exc:
        return _err(f"autonomy_cycle_failed: {exc}", status=500)
    return jsonify({"ok": True, "dry_run": dry_run, "summary": summary})


@tg_api.route("/runs/status/<run_id>", methods=["GET"])
def run_status(run_id: str):
    ctx = _ctx(request)
    try:
        from trustgrid.tg_execution import get_run_record
        row = get_run_record(ctx["token"], ctx["warehouse_id"], run_id)
    except Exception as exc:
        return _err(f"run_status_failed: {exc}", status=500)
    if row is None:
        return _err("run_not_found", status=404)
    try:
        payload = row.to_dict() if hasattr(row, "to_dict") else dict(row)
    except Exception:
        payload = {"row": str(row)}
    return jsonify({"ok": True, "run_id": run_id, "record": payload})


# ── Rule packs ────────────────────────────────────────────────────────────

@tg_api.route("/packs", methods=["GET"])
def list_rule_packs():
    from trustgrid.services.rule_pack_service import list_packs
    ctx = _ctx(request)
    active_only = request.args.get("active_only", "").lower() in ("1", "true", "yes")
    try:
        packs = list_packs(token=ctx["token"], warehouse_id=ctx["warehouse_id"], active_only=active_only)
    except Exception as exc:
        return _err(f"packs_list_failed: {exc}", status=500)
    return jsonify({"ok": True, "count": len(packs), "packs": packs})


@tg_api.route("/packs", methods=["POST"])
def save_rule_pack():
    body = request.get_json(silent=True) or {}
    ctx = _ctx(request)
    if not body.get("pack_name"):
        return _err("pack_name required")
    try:
        from trustgrid.services.rule_pack_service import save_pack, RulePack
        saved = save_pack(RulePack(**{k: body[k] for k in body if k in RulePack.__dataclass_fields__}),
                          token=ctx["token"], warehouse_id=ctx["warehouse_id"])
    except Exception as exc:
        return _err(f"pack_save_failed: {exc}", status=500)
    return jsonify({"ok": True, "pack_id": saved.pack_id, "version": saved.version})


@tg_api.route("/packs/<pack_name>/diff", methods=["GET"])
def diff_rule_pack(pack_name: str):
    ctx = _ctx(request)
    from trustgrid.services.rule_pack_service import list_packs, diff_packs
    try:
        packs = list_packs(token=ctx["token"], warehouse_id=ctx["warehouse_id"])
    except Exception as exc:
        return _err(f"pack_load_failed: {exc}", status=500)
    subset = [p for p in packs if str(p.get("pack_name")) == pack_name]
    a_version = request.args.get("a")
    b_version = request.args.get("b")
    try:
        a = next(p for p in subset if str(p.get("version")) == str(a_version)) if a_version else None
        b = next(p for p in subset if str(p.get("version")) == str(b_version)) if b_version else None
    except StopIteration:
        return _err("version_not_found", status=404)
    if not a or not b:
        if len(subset) < 2:
            return _err("not_enough_versions_to_diff", status=404)
        subset_sorted = sorted(subset, key=lambda p: int(p.get("version") or 0))
        a = a or subset_sorted[-2]
        b = b or subset_sorted[-1]
    return jsonify({"ok": True, "diff": diff_packs(a, b)})


# ── Operator decisions (closed-loop learning) ───────────────────────────

@tg_api.route("/decisions", methods=["GET"])
def list_operator_decisions():
    from trustgrid.services.operator_decision_service import list_decisions, derive_learning_signals
    ctx = _ctx(request)
    limit = int(request.args.get("limit", 200))
    try:
        decisions = list_decisions(
            token=ctx["token"], warehouse_id=ctx["warehouse_id"],
            table_fqn=request.args.get("table_fqn", ""),
            rule_name=request.args.get("rule_name", ""),
            decision_kind=request.args.get("kind", ""),
            limit=limit,
        )
    except Exception as exc:
        return _err(f"decisions_list_failed: {exc}", status=500)
    signals = derive_learning_signals(decisions) if request.args.get("signals") == "1" else None
    payload: dict[str, Any] = {"ok": True, "count": len(decisions), "decisions": decisions}
    if signals is not None:
        payload["signals"] = signals
    return jsonify(payload)


@tg_api.route("/decisions", methods=["POST"])
def record_operator_decision():
    from trustgrid.services.operator_decision_service import record_decision, OperatorDecision, DECISION_KINDS
    body = request.get_json(silent=True) or {}
    kind = str(body.get("decision_kind") or "")
    if kind and kind not in DECISION_KINDS:
        return _err(f"decision_kind must be one of {DECISION_KINDS}")
    ctx = _ctx(request)
    try:
        payload = {k: body[k] for k in body if k in OperatorDecision.__dataclass_fields__}
        decision = OperatorDecision(**payload)
        decision_id = record_decision(decision, token=ctx["token"], warehouse_id=ctx["warehouse_id"])
    except Exception as exc:
        return _err(f"decision_record_failed: {exc}", status=500)
    return jsonify({"ok": True, "decision_id": decision_id})


# ── Lineage-driven plan + dependency waves ──────────────────────────────

@tg_api.route("/lineage-plan/<path:table_fqn>", methods=["GET"])
def lineage_plan(table_fqn: str):
    ctx = _ctx(request)
    max_depth = int(request.args.get("max_depth", 4))
    try:
        from trustgrid.services.lineage_plan_service import generate_lineage_qa_plan
        plan = generate_lineage_qa_plan(table_fqn, ctx["token"], ctx["warehouse_id"], max_depth=max_depth)
    except Exception as exc:
        return _err(f"lineage_plan_failed: {exc}", status=500)
    return jsonify({"ok": True, "plan": plan})


@tg_api.route("/dependency-waves", methods=["POST"])
def dependency_waves():
    body = request.get_json(silent=True) or {}
    rules = body.get("rules") or []
    try:
        from trustgrid.services.rule_dependency_service import build_dependency_waves, DependencyCycleError
        result = build_dependency_waves(rules)
    except DependencyCycleError as exc:
        return _err(f"cycle_detected: {exc}", status=409)
    except Exception as exc:
        return _err(f"dependency_waves_failed: {exc}", status=500)
    # Waves contain full rule dicts — slim them to ids for the JSON payload
    wave_ids = [[str(r.get("rule_id", "")) for r in wave] for wave in result.get("waves", [])]
    return jsonify({
        "ok": True,
        "wave_count": len(wave_ids),
        "wave_rule_ids": wave_ids,
        "external_deps": result.get("external_deps", []),
        "rule_count": result.get("rule_count", 0),
    })


# ── AI Integration ────────────────────────────────────────────────────────

@tg_api.route("/ai/investigate", methods=["POST"])
def ai_investigate():
    body = request.get_json(silent=True) or {}
    ctx = _ctx(request)
    case_id = body.get("case_id")
    case_type = body.get("case_type") or "incident"
    if not case_id:
        return _err("case_id required")
    try:
        from trustgrid.services.runtime_context import resolve_ai_call_config
        ai_cfg = resolve_ai_call_config(session_token=ctx["token"])
        
        from trustgrid.services.platform_summary_service import get_investigation_case_detail
        detail = get_investigation_case_detail(case_id, case_type, ctx["token"], ctx["warehouse_id"])
        
        evidence = detail.get("evidence", [])
        timeline = detail.get("timeline", [])
        lineage = detail.get("lineage", [])
        
        from trustgrid.services.ai_task_service import execute_task
        task_result = execute_task(
            "summarize_incident_cluster",
            token=ctx["token"],
            warehouse_id=ctx["warehouse_id"],
            related_entity_type=case_type,
            related_entity_key=case_id,
            evidence=evidence[:10],
            timeline=timeline[:10],
            lineage=lineage[:5] if isinstance(lineage, list) else [],
            **ai_cfg.as_kwargs(),
        )
        
        if task_result.ok and isinstance(task_result.parsed, dict):
            summary = task_result.parsed.get("summary", "") or str(task_result.raw_text or "")
        else:
            summary = str(task_result.raw_text or "AI summary generation failed.")
        
        return jsonify({"ok": True, "summary": summary, "case_id": case_id})
    except Exception as exc:
        return _err(f"ai_investigate_failed: {exc}", status=500)


@tg_api.route("/ai/generate-rules", methods=["POST"])
def ai_generate_rules():
    body = request.get_json(silent=True) or {}
    ctx = _ctx(request)
    table_fqns = body.get("table_fqns")
    if not table_fqns or not isinstance(table_fqns, list):
        return _err("table_fqns required as a list of strings")
        
    business_context = str(body.get("business_context") or "")
    try:
        from trustgrid.services.runtime_context import resolve_ai_call_config
        ai_cfg = resolve_ai_call_config(session_token=ctx["token"])
        
        from trustgrid.services.ai_cross_table_service import generate_cross_table_rules
        rules = generate_cross_table_rules(
            table_fqns=table_fqns,
            token=ai_cfg.api_key or ctx["token"],
            warehouse_id=ctx["warehouse_id"],
            business_context=business_context,
            **ai_cfg.as_kwargs(),
        )
        return jsonify({"ok": True, "count": len(rules), "rules": rules})
    except Exception as exc:
        return _err(f"ai_generate_rules_failed: {exc}", status=500)


def register_rest_api(server) -> None:
    """Mount the blueprint on the Flask server underlying a Dash app.  Idempotent."""
    if "tg_api" in {bp.name for bp in server.blueprints.values()}:
        return
    server.register_blueprint(tg_api)


__all__ = ["tg_api", "register_rest_api"]
