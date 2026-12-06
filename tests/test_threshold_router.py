from __future__ import annotations

from trustgrid.services.threshold_router import (
    DEFAULT_THRESHOLD,
    ThresholdBreach,
    build_message,
    evaluate_breach,
    route_breach,
)


def test_no_breach_when_pass_rate_above_threshold():
    assert evaluate_breach(pass_rate=0.99, threshold=0.95) is None
    assert evaluate_breach(pass_rate=0.95, threshold=0.95) is None  # boundary


def test_breach_warning_band():
    b = evaluate_breach(pass_rate=0.92, threshold=0.95)
    assert b is not None
    assert b.severity == "warning"


def test_breach_critical_severity_for_large_drop():
    b = evaluate_breach(pass_rate=0.50, threshold=0.95)
    assert b is not None
    assert b.severity == "critical"


def test_default_threshold_used_when_none():
    b = evaluate_breach(pass_rate=DEFAULT_THRESHOLD - 0.30)
    assert b is not None
    assert b.threshold == DEFAULT_THRESHOLD


def test_build_message_includes_metric_date_and_run_id():
    breach = ThresholdBreach(rule_name="r", table_fqn="c.s.t",
                             pass_rate=0.3, threshold=0.95, severity="critical",
                             failure_count=42, run_id="run-1", metric_date="2026-04-26")
    msg = build_message(breach)
    assert "[CRITICAL]" in msg["title"]
    assert "30.0%" in msg["body"]
    assert "run-1" in msg["body"]
    assert "2026-04-26" in msg["body"]
    assert msg["color"] == "#DC2626"


def test_route_breach_dry_run_skips_delivery(monkeypatch):
    monkeypatch.setattr("trustgrid.tg_config.ENGINEER_MODE", False, raising=False)
    breach = ThresholdBreach(rule_name="r", table_fqn="c.s.t",
                             pass_rate=0.30, threshold=0.95, severity="critical")
    rec = route_breach(breach, slack_webhook="https://hooks.example/foo",
                       jira_url="https://jira.example", jira_token="t",
                       jira_project="DQ")
    assert rec["dry_run"] is True
    assert rec["slack"]["sent"] is False
    assert rec["slack"]["skipped_reason"] == "dry_run"
    assert rec["jira"]["sent"] is False


def test_route_breach_no_slack_webhook():
    breach = ThresholdBreach(rule_name="r", table_fqn="t", pass_rate=0.5,
                             threshold=0.95, severity="critical")
    rec = route_breach(breach, engineer_mode=True, dry_run=False,
                       slack_webhook="", jira_url="", jira_token="")
    assert rec["slack"]["skipped_reason"] == "no_webhook_configured"
    assert rec["jira"]["skipped_reason"] == "jira_not_configured"


def test_jira_skipped_below_critical():
    breach = ThresholdBreach(rule_name="r", table_fqn="t", pass_rate=0.92,
                             threshold=0.95, severity="warning")
    rec = route_breach(breach, engineer_mode=True, dry_run=False,
                       jira_url="https://x", jira_token="t", jira_project="DQ")
    assert rec["jira"]["skipped_reason"] == "below_critical_severity"
