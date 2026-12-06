from __future__ import annotations

import json

from trustgrid.tg_execution import (
    delete_runs,
    execute_manual_run,
    get_run_record,
    get_scope_keys_for_run_ids,
    release_next_queued_run,
    run_history,
    run_scope_options,
    trend_frames,
    update_run_status,
)
from trustgrid.tg_db import get_workflow_run, map_databricks_run_status, qry, qry_exec, trigger_workflow
from trustgrid.tg_config import RUNS_TABLE
from trustgrid.execution.lifecycle import build_canonical_execution_bundle
from trustgrid.execution.planner import build_execution_plan
from trustgrid.execution.persistence import persist_run_outcome_to_framework

def get_run_scope_options(token: str):
    return run_scope_options(token)


def plan_execution_request(token: str, warehouse_id: str, request: dict):
    return build_canonical_execution_bundle(request, token=token, warehouse_id=warehouse_id)


def _attach_execution_bundle(result: dict, token: str, warehouse_id: str, request: dict) -> dict:
    if not isinstance(result, dict):
        return result
    try:
        bundle = plan_execution_request(token, warehouse_id, request)
        result["execution_bundle"] = bundle
        result["plan"] = bundle.get("plan", {})
    except Exception as exc:
        result.setdefault("warnings", []).append(f"execution_bundle_unavailable: {exc}")
    return result


def execute_request(token: str, warehouse_id: str, request: dict):
    mode = (request.get("execution_mode") or "sql_warehouse").lower()

    if mode in ["workflow_job", "notebook_job"]:
        return _attach_execution_bundle(execute_workflow_request(token, warehouse_id, request), token, warehouse_id, request)

    if mode in ["pyspark_cluster", "dedicated_compute"]:
        return _attach_execution_bundle(execute_pyspark_request(token, warehouse_id, request), token, warehouse_id, request)

    return _attach_execution_bundle(execute_sql_request(token, warehouse_id, request), token, warehouse_id, request)
    
def get_run_history(token: str, warehouse_id: str):
    return run_history(token, warehouse_id)

def remove_runs(token: str, warehouse_id: str, run_ids: list[str]):
    affected_scope_keys = get_scope_keys_for_run_ids(token, warehouse_id, run_ids)
    count, msg = delete_runs(token, warehouse_id, run_ids)

    released_ids = []
    if count:
        for scope_key in affected_scope_keys:
            promoted = promote_and_trigger_next_queued_run(token, warehouse_id, scope_key)
            if promoted and promoted.get("run_id"):
                released_ids.append(str(promoted["run_id"]))

    if released_ids:
        msg = f"{msg} Released and submitted queued run(s): {', '.join(released_ids)}"

    return count, msg

def get_trends(token: str, warehouse_id: str, **filters):
    return trend_frames(
        token,
        warehouse_id=warehouse_id,
        date_from=filters.get("date_from", ""),
        date_to=filters.get("date_to", ""),
        table_fqns=filters.get("table_fqns") or [],
        rule_names=filters.get("rule_names") or [],
    )


def route_execution_backend(request: dict) -> str:
    mode = (request.get("execution_mode") or "sql_warehouse").strip().lower()
    if mode in {"workflow_job", "notebook_job", "workflow"}:
        return "workflow"
    if mode in {"pyspark_cluster", "dedicated_compute", "compute"}:
        return "pyspark"
    return "sql"


def _parse_job_params(raw):
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        return {"raw_params": text}


def _scope_counts(request: dict) -> tuple[int, int, int]:
    return (
        len(request.get("selected_table_fqns") or []),
        len(request.get("selected_mapping_ids") or []),
        len(request.get("selected_rule_ids") or []),
    )

def _build_scope_key(request: dict) -> str:
    table_key = ",".join(sorted(str(x) for x in (request.get("selected_table_fqns") or [])))
    mapping_key = ",".join(sorted(str(x) for x in (request.get("selected_mapping_ids") or [])))
    rule_key = ",".join(sorted(str(x) for x in (request.get("selected_rule_ids") or [])))

    return "||".join([
        str(request.get("run_mode") or "table"),
        table_key,
        mapping_key,
        rule_key,
        str(request.get("execution_mode") or "sql_warehouse"),
    ])

def finalize_workflow_run(
    token: str,
    warehouse_id: str,
    run_id: str,
    final_status: str,
):
    run_record = get_run_record(token, warehouse_id, run_id)
    if not run_record:
        return {"ok": False, "message": f"Run {run_id} not found."}

    update_run_status(
        run_id=run_id,
        status=final_status,
        change_status="finished" if final_status == "completed" else "finished_with_error",
        token=token,
        warehouse_id=warehouse_id,
    )

    scope_key = str(run_record.get("scope_key") or "").strip()
    promoted = promote_and_trigger_next_queued_run(token, warehouse_id, scope_key) if scope_key else None

    return {
        "ok": True,
        "run_id": run_id,
        "final_status": final_status,
        "released_next_run_id": str((promoted or {}).get("run_id") or ""),
    }

def _set_run_external_ids(token: str, warehouse_id: str, run_id: str, databricks_run_id: str, status_message: str = ""):
    sql = f"""
    UPDATE {RUNS_TABLE}
    SET external_run_id = '{str(databricks_run_id or "").replace("'", "''")}',
        status_message = '{str(status_message or "").replace("'", "''")}'
    WHERE run_id = '{str(run_id or "").replace("'", "''")}'
    """
    return qry_exec(sql, token, warehouse_id, context="set_run_external_ids")


def _get_run_external_ids(token: str, warehouse_id: str, run_id: str):
    record = get_run_record(token, warehouse_id, run_id)
    if not record:
        return {}
    return {
        "run_id": str(record.get("run_id") or ""),
        "scope_key": str(record.get("scope_key") or ""),
        "external_run_id": str(record.get("external_run_id") or ""),
        "status": str(record.get("status") or ""),
        "change_status": str(record.get("change_status") or ""),
    }

def _parse_details_json(raw):
    if isinstance(raw, list):
        return raw
    text = str(raw or "").strip()
    if not text:
        return []
    try:
        value = json.loads(text)
        return value if isinstance(value, list) else []
    except Exception:
        return []


def _build_request_from_queued_run(run_record: dict) -> dict:
    details = _parse_details_json(run_record.get("details_json"))
    head = details[0] if details else {}

    selected_table_fqns = [
        x for x in str(head.get("requested_table_fqns") or "").split(",") if str(x).strip()
    ]
    selected_mapping_ids = [
        x for x in str(head.get("requested_mapping_ids") or "").split(",") if str(x).strip()
    ]
    selected_rule_ids = [
        x for x in str(head.get("requested_rule_ids") or "").split(",") if str(x).strip()
    ]

    return {
        "run_id": str(run_record.get("run_id") or ""),
        "run_mode": str(run_record.get("run_mode") or "table"),
        "execution_mode": str(run_record.get("compute_mode") or "workflow_job"),
        "job_id": str(head.get("job_id") or ""),
        "workflow_name": str(head.get("job_id") or ""),
        "notebook_path": str(head.get("notebook_path") or ""),
        "create_job_if_missing": str(head.get("create_job_if_missing") or "no"),
        "job_params": head.get("job_params") or "",
        "cluster_id": str(head.get("cluster_id") or ""),
        "selected_table_fqns": selected_table_fqns,
        "selected_mapping_ids": selected_mapping_ids,
        "selected_rule_ids": selected_rule_ids,
    }


def _submit_existing_workflow_run(token: str, warehouse_id: str, run_record: dict):
    request = _build_request_from_queued_run(run_record)
    run_id = str(request.get("run_id") or "")
    job_id = request.get("job_id") or request.get("workflow_name")

    if not run_id:
        return {"ok": False, "message": "Released run has no run_id."}

    if not job_id:
        update_run_status(
            run_id=run_id,
            status="trigger_failed",
            change_status="submission_failed",
            token=token,
            warehouse_id=warehouse_id,
        )
        return {"ok": False, "run_id": run_id, "message": "Released run has no job_id."}

    try:
        raw_params = request.get("job_params")
        if isinstance(raw_params, str) and raw_params.strip():
            payload = json.loads(raw_params)
        elif isinstance(raw_params, dict):
            payload = raw_params
        else:
            payload = {}

        if "table_fqns" not in payload:
            payload["table_fqns"] = ",".join(request.get("selected_table_fqns") or [])
        if "mapping_ids" not in payload:
            payload["mapping_ids"] = ",".join(str(x) for x in (request.get("selected_mapping_ids") or []))
        if "rule_ids" not in payload:
            payload["rule_ids"] = ",".join(str(x) for x in (request.get("selected_rule_ids") or []))
        if "run_mode" not in payload:
            payload["run_mode"] = request.get("run_mode", "table")

        # Inject session context into notebook widgets
        from trustgrid.tg_config import TG_CATALOG, get_databricks_host
        if "catalog" not in payload:
            payload["catalog"] = TG_CATALOG
        if "databricks_host" not in payload:
            payload["databricks_host"] = get_databricks_host()
        if "databricks_token" not in payload:
            payload["databricks_token"] = token
        if "warehouse_id" not in payload:
            payload["warehouse_id"] = warehouse_id

        trigger_resp = trigger_workflow(str(job_id), token, payload)

        databricks_run_id = ""
        state_message = ""
        if isinstance(trigger_resp, dict):
            databricks_run_id = str(trigger_resp.get("run_id", "") or "")
            state = trigger_resp.get("state") or {}
            state_message = str(state.get("state_message") or "")

        update_run_status(
            run_id=run_id,
            status="queued",
            change_status="submitted",
            token=token,
            warehouse_id=warehouse_id,
        )
        _set_run_external_ids(
            token=token,
            warehouse_id=warehouse_id,
            run_id=run_id,
            databricks_run_id=databricks_run_id,
            status_message=state_message,
        )

        return {
            "ok": True,
            "run_id": run_id,
            "external_run_id": databricks_run_id,
            "status_message": state_message,
            "trigger_response": trigger_resp,
        }
    except Exception as e:
        update_run_status(
            run_id=run_id,
            status="trigger_failed",
            change_status="submission_failed",
            token=token,
            warehouse_id=warehouse_id,
        )
        return {"ok": False, "run_id": run_id, "message": str(e)}

def reconcile_stale_duplicate_waiting_runs(token: str, warehouse_id: str, scope_key: str = "", run_id: str = ""):
    where = ["status = 'queued'", "change_status = 'duplicate_waiting'"]
    if scope_key:
        safe_scope_key = scope_key.replace("'", "''")
        where.append(f"scope_key = '{safe_scope_key}'")
    if run_id:
        safe_run_id = run_id.replace("'", "''")
        where.append(f"run_id = '{safe_run_id}'")

    df = qry(
        f"""
        SELECT run_id, scope_key
        FROM {RUNS_TABLE}
        WHERE {' AND '.join(where)}
        ORDER BY requested_at ASC
        """,
        token,
        warehouse_id,
        context="reconcile_stale_duplicate_waiting_runs",
    )

    if df.empty:
        return {"ok": True, "message": "No stale duplicate_waiting runs found.", "released": []}

    released = []
    seen_scope_keys = set()

    for _, row in df.iterrows():
        current_scope_key = str(row.get("scope_key") or "").strip()
        if not current_scope_key or current_scope_key in seen_scope_keys:
            continue
        seen_scope_keys.add(current_scope_key)

        promoted = promote_and_trigger_next_queued_run(token, warehouse_id, current_scope_key)
        if promoted and promoted.get("run_id"):
            released.append(str(promoted["run_id"]))

    return {
        "ok": True,
        "released": released,
        "message": f"Released and triggered {len(released)} queued run(s).",
    }

def promote_and_trigger_next_queued_run(token: str, warehouse_id: str, scope_key: str):
    released = release_next_queued_run(token, warehouse_id, scope_key)
    if not released:
        return None

    compute_mode = str(released.get("compute_mode") or "").strip().lower()
    if compute_mode in {"notebook_job", "workflow_job"}:
        return _submit_existing_workflow_run(token, warehouse_id, released)

    return {
        "ok": True,
        "run_id": str(released.get("run_id") or ""),
        "message": "Next queued run released.",
    }

def sync_workflow_run_status(token: str, warehouse_id: str, run_id: str):
    meta = _get_run_external_ids(token, warehouse_id, run_id)
    if not meta:
        return {"ok": False, "message": f"Run {run_id} not found."}

    ext_run_id = meta.get("external_run_id")
    if not ext_run_id:
        return {
            "ok": True,
            "run_id": run_id,
            "status": meta.get("status", "queued"),
            "message": "No Databricks run id recorded yet.",
        }

    payload = get_workflow_run(ext_run_id, token)
    mapped_status, status_message = map_databricks_run_status(payload)

    change_status = "running" if mapped_status == "running" else "submitted"
    if mapped_status == "completed":
        change_status = "finished"
    elif mapped_status == "failed":
        change_status = "finished_with_error"

    update_run_status(
        run_id=run_id,
        status=mapped_status,
        change_status=change_status,
        token=token,
        warehouse_id=warehouse_id,
    )

    _set_run_external_ids(token, warehouse_id, run_id, ext_run_id, status_message)

    released_next = ""
    if mapped_status in {"completed", "failed"}:
        scope_key = meta.get("scope_key", "")
        promoted = promote_and_trigger_next_queued_run(token, warehouse_id, scope_key) if scope_key else None
        released_next = str((promoted or {}).get("run_id") or "")

    return {
        "ok": True,
        "run_id": run_id,
        "external_run_id": ext_run_id,
        "status": mapped_status,
        "status_message": status_message,
        "released_next_run_id": released_next,
        "raw": payload,
    }

def execute_sql_request(token: str, warehouse_id: str, request: dict):
    return execute_manual_run(
        token=token,
        warehouse_id=warehouse_id,
        run_mode=request.get("run_mode", "mapping"),
        selected_rule_ids=request.get("selected_rule_ids") or [],
        selected_mapping_ids=request.get("selected_mapping_ids") or [],
        selected_table_fqns=request.get("selected_table_fqns") or [],
        compute_mode="sql_warehouse",
        job_id="",
        notebook_path="",
        create_job_if_missing="no",
        job_params=request.get("job_params", ""),
        cluster_id="",
    )


def execute_workflow_request(token: str, warehouse_id: str, request: dict):
    result = execute_manual_run(
        token=token,
        warehouse_id=warehouse_id,
        run_mode=request.get("run_mode", "mapping"),
        selected_rule_ids=request.get("selected_rule_ids") or [],
        selected_mapping_ids=request.get("selected_mapping_ids") or [],
        selected_table_fqns=request.get("selected_table_fqns") or [],
        compute_mode="workflow_job",
        job_id=request.get("job_id", ""),
        notebook_path=request.get("notebook_path", ""),
        create_job_if_missing=request.get("create_job_if_missing", "no"),
        job_params=request.get("job_params", ""),
        cluster_id=request.get("cluster_id", ""),
    )

    run_id = result.get("run_id") if isinstance(result, dict) else ""
    job_id = request.get("job_id") or request.get("workflow_name")

    # duplicate queue: do not trigger now
    if isinstance(result, dict) and result.get("status") == "queued" and result.get("change_status") == "duplicate_waiting":
        return result

    if not job_id:
        if run_id:
            update_run_status(
                run_id=run_id,
                status="trigger_failed",
                change_status="submission_failed",
                token=token,
                warehouse_id=warehouse_id,
            )
        if isinstance(result, dict):
            result["status"] = "trigger_failed"
            result["change_status"] = "submission_failed"
            result["message"] = (
                result.get("message", "")
                + " No Job ID provided — run was recorded but no Databricks workflow was triggered."
            )
        return result

    try:
        raw_params = request.get("job_params")
        if isinstance(raw_params, str) and raw_params.strip():
            payload = json.loads(raw_params)
        elif isinstance(raw_params, dict):
            payload = raw_params
        else:
            payload = {}

        if "table_fqns" not in payload:
            payload["table_fqns"] = ",".join(request.get("selected_table_fqns") or [])
        if "mapping_ids" not in payload:
            payload["mapping_ids"] = ",".join(str(x) for x in (request.get("selected_mapping_ids") or []))
        if "rule_ids" not in payload:
            payload["rule_ids"] = ",".join(str(x) for x in (request.get("selected_rule_ids") or []))
        if "run_mode" not in payload:
            payload["run_mode"] = request.get("run_mode", "table")

        # Inject session context into notebook widgets
        from trustgrid.tg_config import TG_CATALOG, get_databricks_host
        if "catalog" not in payload:
            payload["catalog"] = TG_CATALOG
        if "databricks_host" not in payload:
            payload["databricks_host"] = get_databricks_host()
        if "databricks_token" not in payload:
            payload["databricks_token"] = token
        if "warehouse_id" not in payload:
            payload["warehouse_id"] = warehouse_id

        trigger_resp = trigger_workflow(str(job_id), token, payload)

        run_now_id = ""
        state_message = ""
        if isinstance(trigger_resp, dict):
            run_now_id = str(trigger_resp.get("run_id", "") or "")
            state = trigger_resp.get("state") or {}
            state_message = str(state.get("state_message") or "")

        if run_id:
            update_run_status(
                run_id=run_id,
                status="queued",
                change_status="submitted",
                token=token,
                warehouse_id=warehouse_id,
            )
            _set_run_external_ids(
                token=token,
                warehouse_id=warehouse_id,
                run_id=run_id,
                databricks_run_id=run_now_id,
                status_message=state_message,
            )

        if isinstance(result, dict):
            result["status"] = "queued"
            result["change_status"] = "submitted"
            result["external_run_id"] = run_now_id
            result["status_message"] = state_message
            result["message"] = f"Workflow triggered successfully. Job ID {job_id}, Databricks run_id: {run_now_id}."
            result["trigger_response"] = trigger_resp
        return result    
    except Exception as e:
        if run_id:
            update_run_status(
                run_id=run_id,
                status="trigger_failed",
                change_status="submission_failed",
                token=token,
                warehouse_id=warehouse_id,
            )
        if isinstance(result, dict):
            result["status"] = "trigger_failed"
            result["change_status"] = "submission_failed"
            result["message"] = f"Run recorded, but workflow trigger failed: {e}"
        return result

def execute_compute_request(token: str, warehouse_id: str, request: dict):
    return execute_manual_run(
        token=token,
        warehouse_id=warehouse_id,
        run_mode=request.get("run_mode", "mapping"),
        selected_rule_ids=request.get("selected_rule_ids") or [],
        selected_mapping_ids=request.get("selected_mapping_ids") or [],
        selected_table_fqns=request.get("selected_table_fqns") or [],
        compute_mode="pyspark_cluster",
        job_id=request.get("job_id", ""),
        notebook_path=request.get("notebook_path", ""),
        create_job_if_missing=request.get("create_job_if_missing", "no"),
        job_params=request.get("job_params", ""),
        cluster_id=request.get("cluster_id", ""),
    )


def execute_pyspark_request(token: str, warehouse_id: str, request: dict):
    return execute_manual_run(
        token=token,
        warehouse_id=warehouse_id,
        run_mode=request.get("run_mode", "mapping"),
        selected_rule_ids=request.get("selected_rule_ids") or [],
        selected_mapping_ids=request.get("selected_mapping_ids") or [],
        selected_table_fqns=request.get("selected_table_fqns") or [],
        compute_mode="pyspark_cluster",
        job_id=request.get("job_id", ""),
        notebook_path=request.get("notebook_path", ""),
        create_job_if_missing=request.get("create_job_if_missing", "no"),
        job_params=request.get("job_params", ""),
        cluster_id=request.get("cluster_id", ""),
    )


def build_canonical_execution_plan(request: dict):
    return build_execution_plan(request)


def sync_run_result_to_framework(token: str, warehouse_id: str, run_result: dict):
    return persist_run_outcome_to_framework(run_result=run_result, token=token, warehouse_id=warehouse_id)
