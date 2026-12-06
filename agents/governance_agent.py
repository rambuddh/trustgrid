from __future__ import annotations

from agents.framework.agent_base import BaseAgent, AgentState
from trustgrid.services.policy_service import list_policies

class GovernanceAgent(BaseAgent):
    def __init__(self):
        super().__init__("Governance Agent", "Ensures compliance with organization data reliability policies.")

    async def process(self, state: AgentState) -> AgentState:
        token = state.context.get("token")
        if token:
            policies = list_policies(token)
            self.add_message(state, f"Governance verification: Validating against {len(policies)} active reliability policies.")
            state.context["policies"] = policies
        return state
