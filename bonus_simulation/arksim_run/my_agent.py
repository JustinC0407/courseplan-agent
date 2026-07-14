"""ArkSim adapter for the CoursePlan course-planning agent."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

from arksim.config import AgentConfig
from arksim.simulation_engine.agent.base import BaseAgent
from arksim.simulation_engine.tool_types import AgentResponse

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bonus_agent.agent import respond_async  # noqa: E402


class MyAgent(BaseAgent):
    """Custom ArkSim agent wrapper around the CoursePlan agent's respond function."""

    def __init__(self, agent_config: AgentConfig) -> None:
        super().__init__(agent_config)

    async def get_chat_id(self) -> str:
        return str(uuid.uuid4())

    async def execute(self, user_query: str, **kwargs: object) -> str | AgentResponse:
        return await respond_async(user_query)
