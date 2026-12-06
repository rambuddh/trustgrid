from __future__ import annotations

from agents.framework.agent_base import BaseAgent, AgentState
from trustgrid.services.rca_service import _get_upstream_tables

class RCAAgent(BaseAgent):
    def __init__(self):
        super().__init__("RCA Agent", "Performs root cause analysis by tracing failures through the lineage graph.")

    async def process(self, state: AgentState) -> AgentState:
        failing_table = state.context.get("failing_table")
        token = state.context.get("token")
        if failing_table and token:
            upstream = _get_upstream_tables(failing_table, token)
            self.add_message(state, f"Investigated {failing_table}. Identified {len(upstream)} upstream dependencies for analysis.")
            state.context["upstream_impact"] = upstream
        return state
