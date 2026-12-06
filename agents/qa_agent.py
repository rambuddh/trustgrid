from __future__ import annotations

from agents.framework.agent_base import BaseAgent, AgentState
from trustgrid.services.ai_qa_service import build_table_profile

class QAAgent(BaseAgent):
    def __init__(self):
        super().__init__("QA Agent", "Generates high-value data quality rules based on table profiles.")

    async def process(self, state: AgentState) -> AgentState:
        target = state.context.get("target_table")
        token = state.context.get("token")
        if target and token:
            profile = build_table_profile(target, token)
            self.add_message(state, f"Generated profile for {target}. Recommended primary keys: {profile.get('candidate_primary_keys')}")
            state.context["profile"] = profile
        return state
