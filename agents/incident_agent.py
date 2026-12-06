from __future__ import annotations

from agents.framework.agent_base import BaseAgent, AgentState
from trustgrid.services.incident_service import list_incidents

class IncidentAgent(BaseAgent):
    def __init__(self):
        super().__init__("Incident Agent", "Orchestrates the lifecycle of data quality incidents.")

    async def process(self, state: AgentState) -> AgentState:
        token = state.context.get("token")
        if token:
            incidents = list_incidents(token=token)
            self.add_message(state, f"Active platform scan: {len(incidents)} open incidents currently tracked.")
            state.context["incidents"] = incidents
        return state
