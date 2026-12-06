from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class RuleTemplateModel:
    name: str
    rule_type: str
    description: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    ai_generated: bool = True
    confidence_score: float = 0.0
    domain: str = ""
    layer: str = ""
    status: str = "draft"
    source: str = "platform"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RuleInstanceModel:
    template_id: str
    table_fqn: str
    column_name: str = ""
    status: str = "draft"
    thresholds: dict[str, Any] = field(default_factory=dict)
    source_rule_id: str = ""
    source_mapping_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ExecutionTarget:
    table_fqn: str = ""
    mapping_id: str = ""
    rule_id: str = ""
    instance_id: str = ""
    column_name: str = ""

    def scope_identity(self) -> str:
        return "|".join([
            self.table_fqn.strip(),
            str(self.mapping_id or "").strip(),
            str(self.rule_id or "").strip(),
            str(self.instance_id or "").strip(),
            str(self.column_name or "").strip(),
        ])


@dataclass(slots=True)
class ExecutionPlan:
    run_mode: str
    execution_mode: str
    scope_key: str
    targets: list[ExecutionTarget] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_mode": self.run_mode,
            "execution_mode": self.execution_mode,
            "scope_key": self.scope_key,
            "targets": [asdict(t) for t in self.targets],
            "metadata": dict(self.metadata),
            "created_at": self.created_at,
        }


@dataclass(slots=True)
class RecommendationModel:
    recommendation_type: str
    entity_type: str
    entity_key: str
    title: str
    summary: str = ""
    priority: str = "medium"
    confidence_score: float = 0.0
    status: str = "open"
    evidence: dict[str, Any] = field(default_factory=dict)
    proposed_payload: dict[str, Any] = field(default_factory=dict)
    source: str = "platform"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
