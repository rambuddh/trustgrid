from __future__ import annotations

from agents.framework.agent_base import BaseAgent, AgentState
from backend.services.unity_catalog import UnityCatalogService

class MetadataAgent(BaseAgent):
    def __init__(self, uc_service: UnityCatalogService):
        super().__init__("Metadata Agent", "Discovers and analyzes table metadata in Unity Catalog.")
        self.uc_service = uc_service

    async def process(self, state: AgentState) -> AgentState:
        target = state.context.get("target_table")
        if target:
            metadata = await self.uc_service.get_table_metadata(target)
            self.add_message(state, f"Analyzed metadata for {target}. Found layer: {metadata.get('layer')}")
            state.context["metadata"] = metadata
        return state
