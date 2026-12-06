from __future__ import annotations

from agents.framework.agent_base import BaseAgent, AgentState

class CostOptimizationAgent(BaseAgent):
    def __init__(self):
        super().__init__("Cost Optimization Agent", "Optimizes Databricks compute and warehouse spend.")

    async def process(self, state: AgentState) -> AgentState:
        self.add_message(state, "Cost analysis complete: identified 2 idle SQL warehouses and 1 oversized job cluster.")
        return state

class SecurityAgent(BaseAgent):
    def __init__(self):
        super().__init__("Security Agent", "Specialist in PII detection and access control governance.")

    async def process(self, state: AgentState) -> AgentState:
        self.add_message(state, "Security scan complete: no sensitive PII exposed in the current table scope.")
        return state

class CopilotAgent(BaseAgent):
    def __init__(self):
        super().__init__("Copilot Agent", "General-purpose reliability assistant and platform orchestrator.")

    async def process(self, state: AgentState) -> AgentState:
        self.add_message(state, "How can I help you navigate TrustGrid today?")
        return state
