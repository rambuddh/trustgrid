from __future__ import annotations

from agents.framework.agent_base import BaseAgent, AgentState
from trustgrid.services.anomaly_service import detect_anomalies

class DriftAgent(BaseAgent):
    def __init__(self):
        super().__init__("Drift Agent", "Monitors schema and data distribution drift over time.")

    async def process(self, state: AgentState) -> AgentState:
        table = state.context.get("target_table")
        token = state.context.get("token")
        if table and token:
            anomalies = detect_anomalies(table, token)
            self.add_message(state, f"Schema/Data drift check for {table}: Found {len(anomalies)} potential issues.")
            state.context["drift_anomalies"] = anomalies
        return state
