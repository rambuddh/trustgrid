"""
trustgrid/services/operator_decision_service.py
Closed-loop operator learning.

Every time an operator resolves or dismisses an incident / recommendation /
anomaly, record the decision with full context so the system can learn:

  - which rules repeatedly cause false-positives (auto-suppress candidates)
  - which thresholds operators override (auto-tune candidates)
  - which tables get escalated (priority boost candidates)
  - which remediation actions worked (suggestion candidates)

Decisions are write-only from the app, read-only for analysis, and stored
in the dedicated ``qa_operator_decisions`` Delta table.

This module is pure logic + DDL — it has no Dash dependencies and can be
invoked from callbacks, REST endpoints, or scheduled jobs.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any

from trustgrid.tg_db import qry, qry_exec
from trustgrid.tg_config import DynamicTableRef
OPERATOR_DECISIONS_TABLE = DynamicTableRef("qa_operator_decisions")

DECISION_KINDS = (
    "suppress",       # operator marked as known issue / acceptable
    "escalate",       # pushed to incident / Jira / Slack
    "fix_upstream",   # remediated at upstream source
    "tune_threshold", # adjusted rule threshold / parameters
    "reject_rule",    # decided rule itself is wrong
    "approve_rule",   # confirmed rule is correct
    "dismiss",        # closed with no action
)


@dataclass
class OperatorDecision:
    decision_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    decision_kind: str = "dismiss"
    entity_type: str = ""            # rule | instance | incident | recommendation | anomaly
    entity_key: str = ""
    table_fqn: str = ""
    rule_name: str = ""
    actor: str = "operator"
    reason: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    outcome: str = ""                # resolved | pending | reopened
    confidence: float = 1.0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def _sanitize(v: str) -> str:
    return (v or "").replace("'", "''")


def ensure_decisions_table(token: str, warehouse_id: str = "") -> bool:
    ddl = f"""
    CREATE TABLE IF NOT EXISTS {OPERATOR_DECISIONS_TABLE} (
        decision_id STRING NOT NULL,
        decision_kind STRING,
        entity_type STRING,
        entity_key STRING,
        table_fqn STRING,
        rule_name STRING,
        actor STRING,
        reason STRING,
        evidence STRING,
        outcome STRING,
        confidence DOUBLE,
        created_at STRING
    ) USING DELTA
    """
    return bool(qry_exec(ddl, token, warehouse_id, context="ensure_operator_decisions"))


def record_decision(decision: OperatorDecision | dict, *, token: str, warehouse_id: str = "") -> str:
    """Persist a single operator decision.  Returns the decision_id."""
    if isinstance(decision, dict):
        decision = OperatorDecision(**{k: v for k, v in decision.items() if k in OperatorDecision.__dataclass_fields__})
    ensure_decisions_table(token, warehouse_id)
    payload_json = json.dumps(decision.evidence or {}, default=str)
    sql = f"""
    INSERT INTO {OPERATOR_DECISIONS_TABLE}
      (decision_id, decision_kind, entity_type, entity_key, table_fqn, rule_name,
       actor, reason, evidence, outcome, confidence, created_at)
    VALUES
      ('{_sanitize(decision.decision_id)}', '{_sanitize(decision.decision_kind)}',
       '{_sanitize(decision.entity_type)}', '{_sanitize(decision.entity_key)}',
       '{_sanitize(decision.table_fqn)}', '{_sanitize(decision.rule_name)}',
       '{_sanitize(decision.actor)}', '{_sanitize(decision.reason)}',
       '{_sanitize(payload_json)}', '{_sanitize(decision.outcome)}',
       {float(decision.confidence or 0.0)}, '{_sanitize(decision.created_at)}')
    """
    qry_exec(sql, token, warehouse_id, context="record_operator_decision")
    return decision.decision_id


def list_decisions(*, token: str, warehouse_id: str = "",
                   table_fqn: str = "", rule_name: str = "",
                   decision_kind: str = "", limit: int = 200) -> list[dict[str, Any]]:
    filters: list[str] = []
    if table_fqn:
        filters.append(f"table_fqn = '{_sanitize(table_fqn)}'")
    if rule_name:
        filters.append(f"rule_name = '{_sanitize(rule_name)}'")
    if decision_kind:
        filters.append(f"decision_kind = '{_sanitize(decision_kind)}'")
    where = ("WHERE " + " AND ".join(filters)) if filters else ""
    sql = f"""
    SELECT decision_id, decision_kind, entity_type, entity_key, table_fqn,
           rule_name, actor, reason, evidence, outcome, confidence, created_at
    FROM {OPERATOR_DECISIONS_TABLE}
    {where}
    ORDER BY created_at DESC
    LIMIT {int(limit)}
    """
    df = qry(sql, token, warehouse_id, context="list_operator_decisions")
    if df is None or df.empty:
        return []
    out: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        item = row.to_dict()
        raw = item.get("evidence") or "{}"
        try:
            item["evidence"] = json.loads(raw) if isinstance(raw, str) else (raw or {})
        except Exception:
            item["evidence"] = {}
        out.append(item)
    return out


def derive_learning_signals(decisions: list[dict[str, Any]]) -> dict[str, Any]:
    """Pure-function analysis of a decision list.  Returns actionable signals:

    - ``suppress_candidates``:    (rule_name, table_fqn) frequently suppressed
    - ``tune_candidates``:        rules repeatedly threshold-tuned
    - ``escalation_hotspots``:    tables with high escalation volume
    - ``false_positive_rules``:   rules with reject_rule > approve_rule
    """
    counts: dict[str, dict[str, int]] = {}
    hotspots: dict[str, int] = {}
    rule_reject: dict[str, int] = {}
    rule_approve: dict[str, int] = {}
    tune_counts: dict[str, int] = {}

    for d in decisions or []:
        kind = str(d.get("decision_kind") or "")
        rule = str(d.get("rule_name") or "")
        table = str(d.get("table_fqn") or "")
        key = f"{rule}::{table}"

        if kind == "suppress":
            counts.setdefault(key, {"rule_name": rule, "table_fqn": table, "count": 0})
            counts[key]["count"] += 1
        elif kind == "escalate" and table:
            hotspots[table] = hotspots.get(table, 0) + 1
        elif kind == "tune_threshold" and rule:
            tune_counts[rule] = tune_counts.get(rule, 0) + 1
        elif kind == "reject_rule" and rule:
            rule_reject[rule] = rule_reject.get(rule, 0) + 1
        elif kind == "approve_rule" and rule:
            rule_approve[rule] = rule_approve.get(rule, 0) + 1

    suppress_candidates = sorted(
        [v for v in counts.values() if v["count"] >= 3],
        key=lambda v: v["count"], reverse=True,
    )
    tune_candidates = sorted(
        [{"rule_name": r, "count": c} for r, c in tune_counts.items() if c >= 2],
        key=lambda v: v["count"], reverse=True,
    )
    escalation_hotspots = sorted(
        [{"table_fqn": t, "count": c} for t, c in hotspots.items()],
        key=lambda v: v["count"], reverse=True,
    )[:20]
    false_positive_rules = sorted(
        [
            {"rule_name": r, "rejects": rule_reject[r], "approves": rule_approve.get(r, 0)}
            for r in rule_reject
            if rule_reject[r] > rule_approve.get(r, 0)
        ],
        key=lambda v: v["rejects"] - v["approves"], reverse=True,
    )

    return {
        "suppress_candidates": suppress_candidates,
        "tune_candidates": tune_candidates,
        "escalation_hotspots": escalation_hotspots,
        "false_positive_rules": false_positive_rules,
        "decision_count": len(decisions or []),
    }


def decision_to_dict(decision: OperatorDecision) -> dict[str, Any]:
    return asdict(decision)


__all__ = [
    "OPERATOR_DECISIONS_TABLE",
    "DECISION_KINDS",
    "OperatorDecision",
    "ensure_decisions_table",
    "record_decision",
    "list_decisions",
    "derive_learning_signals",
    "decision_to_dict",
]
