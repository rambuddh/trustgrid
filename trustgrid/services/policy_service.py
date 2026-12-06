from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

import requests

from ..tg_db import qry, qry_exec
from ..tg_config import MONITOR_TABLE

_log = logging.getLogger("trustgrid.policy")

POLICY_TABLE = f"{MONITOR_TABLE}_policies"

def list_policies(token: str, warehouse_id: str = ""):
    return qry(
        f"""
        SELECT policy_id, table_fqn, is_active, frequency, execution_mode,
               trigger_mode, warehouse_id, workflow_name, cluster_id,
               custom_cron, run_window_start, run_window_end,
               notify_on_failure, slack_channel, rule_scope,
               policy_json, created_at, updated_at
        FROM {POLICY_TABLE}
        ORDER BY updated_at DESC
        """,
        token,
        warehouse_id,
    )

def upsert_policy(policy: dict, token: str, warehouse_id: str = ""):
    now = datetime.utcnow().isoformat()
    table_fqn = _safe(policy.get("table_fqn"))
    policy_id = _safe(policy.get("policy_id") or f"{table_fqn}__default")
    payload_json = _safe(json.dumps(policy))

    sql = f"""
    MERGE INTO {POLICY_TABLE} t
    USING (
      SELECT
        '{policy_id}' AS policy_id,
        '{table_fqn}' AS table_fqn,
        {str(bool(policy.get("is_active", True))).lower()} AS is_active,
        '{_safe(policy.get("frequency", "daily"))}' AS frequency,
        '{_safe(policy.get("execution_mode", "sql_warehouse"))}' AS execution_mode,
        '{_safe(policy.get("trigger_mode", "schedule"))}' AS trigger_mode,
        '{_safe(policy.get("warehouse_id", ""))}' AS warehouse_id,
        '{_safe(policy.get("workflow_name", ""))}' AS workflow_name,
        '{_safe(policy.get("cluster_id", ""))}' AS cluster_id,
        '{_safe(policy.get("custom_cron", ""))}' AS custom_cron,
        '{_safe(policy.get("run_window_start", ""))}' AS run_window_start,
        '{_safe(policy.get("run_window_end", ""))}' AS run_window_end,
        {str(bool(policy.get("notify_on_failure", True))).lower()} AS notify_on_failure,
        '{_safe(policy.get("slack_channel", ""))}' AS slack_channel,
        '{_safe(policy.get("rule_scope", "all_active"))}' AS rule_scope,
        '{payload_json}' AS policy_json,
        '{now}' AS updated_at,
        '{now}' AS created_at
    ) s
    ON t.policy_id = s.policy_id
    WHEN MATCHED THEN UPDATE SET
      table_fqn=s.table_fqn,
      is_active=s.is_active,
      frequency=s.frequency,
      execution_mode=s.execution_mode,
      trigger_mode=s.trigger_mode,
      warehouse_id=s.warehouse_id,
      workflow_name=s.workflow_name,
      cluster_id=s.cluster_id,
      custom_cron=s.custom_cron,
      run_window_start=s.run_window_start,
      run_window_end=s.run_window_end,
      notify_on_failure=s.notify_on_failure,
      slack_channel=s.slack_channel,
      rule_scope=s.rule_scope,
      policy_json=s.policy_json,
      updated_at=s.updated_at
    WHEN NOT MATCHED THEN INSERT *
    """
    return qry_exec(sql, token, warehouse_id)

def get_policy_for_table(table_fqn: str, token: str, warehouse_id: str = ""):
    df = qry(
        f"SELECT * FROM {POLICY_TABLE} WHERE table_fqn='{_safe(table_fqn)}' ORDER BY updated_at DESC",
        token,
        warehouse_id,
    )
    return df.iloc[0].to_dict() if not df.empty else None

def send_slack_alert(
    webhook_url: str,
    run_summary: dict[str, Any],
) -> bool:
    """
    Post a rich Slack block-kit message when a QA run completes with failures.

    run_summary keys: table_fqn, total_checks, passed_checks, failed_checks,
                      run_id, status, trigger_source, app_url (optional)
    Returns True on success.
    """
    if not webhook_url:
        return False

    table  = run_summary.get("table_fqn", "unknown table")
    total  = run_summary.get("total_checks", 0)
    passed = run_summary.get("passed_checks", 0)
    failed = run_summary.get("failed_checks", 0)
    status = str(run_summary.get("status", "completed")).upper()
    run_id = run_summary.get("run_id", "")
    source = run_summary.get("trigger_source", "manual")
    app_url = run_summary.get("app_url", "")

    pass_rate = round(passed / total * 100, 1) if total else 0
    colour = "#DC2626" if failed else "#16A34A"
    icon   = ":red_circle:" if failed else ":white_check_mark:"

    blocks: list[dict] = [
        {
            "type": "header",
            "text": {"type": "plain_text",
                     "text": f"{icon} TrustGrid QA — {status}"},
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Table*\n`{table}`"},
                {"type": "mrkdwn", "text": f"*Trigger*\n{source}"},
                {"type": "mrkdwn", "text": f"*Checks*\n{total} total"},
                {"type": "mrkdwn", "text": f"*Pass rate*\n{pass_rate}%"},
                {"type": "mrkdwn", "text": f"*Passed*\n:white_check_mark: {passed}"},
                {"type": "mrkdwn", "text": f"*Failed*\n:x: {failed}"},
            ],
        },
    ]

    if run_id:
        blocks.append({
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": f"Run ID: `{run_id}`"}],
        })

    if app_url and failed:
        blocks.append({
            "type": "actions",
            "elements": [{
                "type": "button",
                "text": {"type": "plain_text", "text": "View Failed Records"},
                "url": f"{app_url.rstrip('/')}/failed-records",
                "style": "danger",
            }],
        })

    payload = {"attachments": [{"color": colour, "blocks": blocks}]}

    try:
        r = requests.post(webhook_url, json=payload, timeout=10)
        if r.status_code != 200:
            _log.warning("[slack] alert failed HTTP %s: %s", r.status_code, r.text[:200])
            return False
        return True
    except Exception as exc:
        _log.warning("[slack] alert exception: %s", exc)
        return False


def notify_run_completion(
    run_summary: dict[str, Any],
    token: str,
    warehouse_id: str = "",
) -> None:
    """
    After a QA run, look up the table's policy and fire Slack if failures exist
    and notify_on_failure is enabled.
    """
    table_fqn = run_summary.get("table_fqn", "")
    failed    = int(run_summary.get("failed_checks", 0))
    if not table_fqn or not failed:
        return

    # Suppress alert if ALL failing details are acknowledged known issues
    details = run_summary.get("details", [])
    if details:
        unacknowledged = [
            d for d in details
            if d.get("status") == "failed" and not d.get("known_issue", False)
        ]
        if not unacknowledged:
            _log.info("[slack] all failures for %s are acknowledged — alert suppressed", table_fqn)
            return

    try:
        policy = get_policy_for_table(table_fqn, token, warehouse_id)
        if not policy:
            return
        if not policy.get("notify_on_failure"):
            return
        webhook = str(policy.get("slack_channel") or "").strip()
        if not webhook:
            return
        send_slack_alert(webhook, run_summary)
    except Exception as exc:
        _log.debug("[slack] notify skipped: %s", exc)


def _safe(v) -> str:
    return str(v or "").replace("'", "''")