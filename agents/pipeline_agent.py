from __future__ import annotations

from agents.framework.agent_base import BaseAgent, AgentState
from trustgrid.services.lineage_plan_service import generate_lineage_qa_plan

class PipelineAgent(BaseAgent):
    def __init__(self):
        super().__init__("Pipeline Agent", "Analyzes pipeline health and generates lineage-aware QA plans.")

    async def process(self, state: AgentState) -> AgentState:
        target = state.context.get("target_table")
        token = state.context.get("token")
        if target and token:
            plan = generate_lineage_qa_plan(target, token)
            self.add_message(state, f"Multi-table QA plan generated for {target}. Summary: {plan.get('summary')}")
            state.context["lineage_plan"] = plan
        return state
