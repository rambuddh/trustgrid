from __future__ import annotations

from agents.framework.agent_base import BaseAgent, AgentState
from trustgrid.services.ai_task_service import execute_task

class RemediationAgent(BaseAgent):
    def __init__(self):
        super().__init__("Remediation Agent", "Generates and triggers autonomous remediation plans.")

    async def process(self, state: AgentState) -> AgentState:
        summary = state.context.get("incident_summary")
        token = state.context.get("token")
        if summary and token:
            task_result = execute_task("draft_remediation", incident_summary=summary, evidence_rows=[], token=token)
            plan = task_result.parsed.get("remediation_plan")
            self.add_message(state, f"Remediation strategy drafted: {plan}")
            state.context["remediation_plan"] = plan
        return state
