from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class AutonomyPolicy:
    mode: str = "recommend"
    auto_jira: bool = False
    auto_slack: bool = False
    min_confidence_for_action: float = 0.85
    min_confidence_for_incident: float = 0.75


def policy_from_mode(mode: str) -> AutonomyPolicy:
    normalized = str(mode or "recommend").strip().lower()
    if normalized == "jira_slack":
        return AutonomyPolicy(mode=normalized, auto_jira=True, auto_slack=True)
    if normalized == "jira":
        return AutonomyPolicy(mode=normalized, auto_jira=True, auto_slack=False)
    return AutonomyPolicy(mode="recommend", auto_jira=False, auto_slack=False)
