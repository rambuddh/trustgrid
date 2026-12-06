from __future__ import annotations

from trustgrid.callbacks.anomaly_detail import _apply_filters


def _a(sev, metric="pass_rate_drop", table="c.s.t"):
    return {"severity": sev, "metric": metric, "table_fqn": table, "z_score": 3.0}


def test_all_filters_passthrough():
    rows = [_a("critical"), _a("warning")]
    assert _apply_filters(rows, "all", "all") == rows


def test_severity_filter_keeps_only_matching():
    rows = [_a("critical"), _a("warning"), _a("critical")]
    out = _apply_filters(rows, "critical", "all")
    assert len(out) == 2
    assert all(r["severity"] == "critical" for r in out)


def test_metric_filter_matches_prefix_for_check_count():
    rows = [
        _a("warning", metric="check_count_spike"),
        _a("warning", metric="check_count_drop"),
        _a("warning", metric="pass_rate_drop"),
    ]
    out = _apply_filters(rows, "all", "check_count")
    assert len(out) == 2
    assert all(r["metric"].startswith("check_count") for r in out)


def test_metric_filter_exact_match_for_other_kinds():
    rows = [_a("warning", metric="pass_rate_drop"), _a("warning", metric="failure_count")]
    out = _apply_filters(rows, "all", "failure_count")
    assert len(out) == 1
    assert out[0]["metric"] == "failure_count"


def test_combined_filters():
    rows = [
        _a("critical", metric="failure_count"),
        _a("warning", metric="failure_count"),
        _a("critical", metric="pass_rate_drop"),
    ]
    out = _apply_filters(rows, "critical", "failure_count")
    assert len(out) == 1
    assert out[0]["severity"] == "critical" and out[0]["metric"] == "failure_count"


def test_empty_input_returns_empty():
    assert _apply_filters([], "all", "all") == []
    assert _apply_filters(None, "critical", "failure_count") == []
