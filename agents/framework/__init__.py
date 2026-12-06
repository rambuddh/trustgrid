from __future__ import annotations

from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

class AgentMessage(BaseModel):
    role: str
    content: str
    tool_calls: Optional[List[Dict[str, Any]]] = None

class AgentState(BaseModel):
    """Shared state for the multi-agent system."""
    session_id: str
    messages: List[AgentMessage] = []
    plan: List[str] = []
    context: Dict[str, Any] = {}
    next_agent: Optional[str] = None

class Planner:
    """Decomposes complex data reliability tasks into agent steps."""
    def create_plan(self, task: str, context: Dict[str, Any]) -> List[str]:
        # Implementation would use LLM to generate steps
        return [f"step: {task}"]

class AgentRegistry:
    """Central registry for all active agents."""
    def __init__(self):
        self._agents = {}

    def register_agent(self, name: str, agent_class: Any):
        self._agents[name] = agent_class

    def get_agent(self, name: str) -> Any:
        return self._agents.get(name)

class WorkflowExecutor:
    """Executes the LangGraph-style agent loop."""
    async def run(self, state: AgentState, registry: AgentRegistry) -> AgentState:
        while state.next_agent:
            agent = registry.get_agent(state.next_agent)
            if not agent:
                break
            state = await agent.process(state)
        return state
