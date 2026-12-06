from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass(slots=True)
class IncidentModel:
    incident_id: str = ""
    incident_key: str = ""
    table_fqn: str = ""
    rule_name: str = ""
    severity: str = "warning"
    status: str = "open"
    summary: str = ""
    owner: str = ""
    run_id: str = ""
    failure_count: int = 0
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
