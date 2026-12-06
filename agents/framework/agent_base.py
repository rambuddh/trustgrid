from __future__ import annotations

from typing import Any, Dict
from . import AgentState, AgentMessage

class BaseAgent:
    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description

    async def process(self, state: AgentState) -> AgentState:
        """Process the current state and return the updated state."""
        raise NotImplementedError("Subclasses must implement process()")

    def add_message(self, state: AgentState, content: str, role: str = "assistant"):
        state.messages.append(AgentMessage(role=role, content=content))
