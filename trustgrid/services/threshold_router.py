"""
trustgrid/services/threshold_router.py
Threshold breach → Slack / Jira routing.

When a rule's pass_rate drops below its configured threshold (or the
AI-inferred dynamic threshold), the router decides which downstream channels
fire and assembles the message body.  Routing is gated by Engineer Mode in
Engineer mode the router auto-fires; otherwise it returns a draft for
operator review.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any

_log = logging.getLogger("trustgrid.threshold_router")


DEFAULT_THRESHOLD = 0.95   # 95% pass rate
WARN_BAND = 0.05           # within 5pp of threshold = warning


@dataclass
class ThresholdBreach:
    rule_name: str
    table_fqn: str
    pass_rate: float
    threshold: float
    severity: str = "warning"  # info | warning | critical
    failure_count: int = 0
    run_id: str = ""
    metric_date: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def evaluate_breach(*, pass_rate: float, threshold: float | None = None,
                    failure_count: int = 0) -> ThresholdBreach | None:
    """Return a breach object when pass_rate violates threshold; else None."""
    eff_threshold = float(threshold if threshold is not None else DEFAULT_THRESHOLD)
    pr = float(pass_rate or 0.0)
    if pr >= eff_threshold:
        return None
    if pr >= eff_threshold - WARN_BAND:
        sev = "warning"
    elif pr >= max(0.0, eff_threshold - 0.20):
        sev = "warning"
    else:
        sev = "critical"
    return ThresholdBreach(
        rule_name="",
        table_fqn="",
        pass_rate=pr,
        threshold=eff_threshold,
        severity=sev,
        failure_count=int(failure_count or 0),
    )


def build_message(breach: ThresholdBreach) -> dict[str, str]:
    """Return ``{title, body, color}`` text payload for any channel."""
    color = {"critical": "#DC2626", "warning": "#D97706"}.get(breach.severity, "#0EA5E9")
    title = f"[{breach.severity.upper()}] {breach.rule_name or 'rule'} on {breach.table_fqn or 'unknown table'}"
    body = (
        f"Pass rate {breach.pass_rate:.1%} fell below threshold "
        f"{breach.threshold:.1%}. {breach.failure_count} failure(s)."
    )
    if breach.metric_date:
        body += f" metric_date={breach.metric_date}."
    if breach.run_id:
        body += f" run_id={breach.run_id}."
    return {"title": title, "body": body, "color": color}


def route_breach(
    breach: ThresholdBreach,
    *,
    engineer_mode: bool | None = None,
    slack_webhook: str = "",
    jira_url: str = "",
    jira_token: str = "",
    jira_project: str = "",
    dry_run: bool | None = None,
) -> dict[str, Any]:
    """Route the breach to Slack + Jira.  In dry-run / non-engineer mode
    returns the draft payload without firing.  Always returns a structured
    audit record so callers can persist it.
    """
    from trustgrid.tg_config import (
        ENGINEER_MODE,
        JIRA_URL as CFG_JIRA_URL,
        JIRA_TOKEN as CFG_JIRA_TOKEN,
        JIRA_PROJECT_KEY as CFG_JIRA_PROJECT,
    )
    if engineer_mode is None:
        engineer_mode = ENGINEER_MODE
    if dry_run is None:
        dry_run = not engineer_mode

    msg = build_message(breach)
    record: dict[str, Any] = {
        "breach": breach.__dict__,
        "message": msg,
        "engineer_mode": bool(engineer_mode),
        "dry_run": bool(dry_run),
        "slack": {"sent": False, "skipped_reason": ""},
        "jira": {"sent": False, "skipped_reason": ""},
    }

    # Slack delivery
    sw = (slack_webhook or os.environ.get("TG_SLACK_WEBHOOK", "") or "").strip()
    if not sw:
        record["slack"]["skipped_reason"] = "no_webhook_configured"
    elif dry_run:
        record["slack"]["skipped_reason"] = "dry_run"
    else:
        try:
            from trustgrid.services.policy_service import send_slack_alert
            send_slack_alert(sw, {"title": msg["title"], "body": msg["body"], "color": msg["color"]})
            record["slack"]["sent"] = True
        except Exception as exc:
            record["slack"]["skipped_reason"] = f"error:{exc}"
            _log.warning("slack delivery failed: %s", exc)

    # Jira delivery — minimal REST fallback to avoid hard dep on extra modules
    jurl = (jira_url or CFG_JIRA_URL or "").strip().rstrip("/")
    jtok = (jira_token or CFG_JIRA_TOKEN or "").strip()
    jproj = (jira_project or CFG_JIRA_PROJECT or "DQ").strip()
    if not jurl or not jtok:
        record["jira"]["skipped_reason"] = "jira_not_configured"
    elif dry_run:
        record["jira"]["skipped_reason"] = "dry_run"
    elif breach.severity != "critical":
        record["jira"]["skipped_reason"] = "below_critical_severity"
    else:
        try:
            import requests
            payload = {
                "fields": {
                    "project": {"key": jproj},
                    "summary": msg["title"],
                    "description": msg["body"] + "\n\nGenerated by TrustGrid threshold router.",
                    "issuetype": {"name": "Bug"},
                }
            }
            resp = requests.post(
                f"{jurl}/rest/api/2/issue",
                data=json.dumps(payload),
                headers={"Authorization": f"Bearer {jtok}",
                         "Content-Type": "application/json"},
                timeout=10,
            )
            if resp.status_code in (200, 201):
                record["jira"]["sent"] = True
                try:
                    record["jira"]["issue_key"] = resp.json().get("key")
                except Exception:
                    pass
            else:
                record["jira"]["skipped_reason"] = f"http_{resp.status_code}"
        except Exception as exc:
            record["jira"]["skipped_reason"] = f"error:{exc}"
            _log.warning("jira delivery failed: %s", exc)

    return record


def evaluate_and_route(
    *,
    rule_name: str,
    table_fqn: str,
    pass_rate: float,
    failure_count: int = 0,
    threshold: float | None = None,
    run_id: str = "",
    metric_date: str = "",
    **routing_kwargs: Any,
) -> dict[str, Any] | None:
    """One-call helper: build breach, route, return audit record (or None
    when no breach)."""
    breach = evaluate_breach(pass_rate=pass_rate, threshold=threshold, failure_count=failure_count)
    if breach is None:
        return None
    breach.rule_name = rule_name or ""
    breach.table_fqn = table_fqn or ""
    breach.run_id = run_id or ""
    breach.metric_date = metric_date or ""
    return route_breach(breach, **routing_kwargs)


__all__ = [
    "DEFAULT_THRESHOLD",
    "ThresholdBreach",
    "evaluate_breach",
    "build_message",
    "route_breach",
    "evaluate_and_route",
]
