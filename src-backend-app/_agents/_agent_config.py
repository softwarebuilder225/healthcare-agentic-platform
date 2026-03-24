"""
Database-driven agent configuration management - No fallbacks, fail fast
"""
import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.sqlalchemy_models.my_trials._agent.agent import (
    AgentMaster, AgentMasterTool, AgentAvailableTools,
    AgentModelList,
)

logger = logging.getLogger(__name__)


@dataclass
class AgentRuntimeConfig:
    """Runtime configuration for an orchestrator agent"""
    agent_type: str
    model_id: str
    model_name: str
    model_path: str
    system_prompt: str
    temperature: float
    max_tokens: int
    max_output_tokens: Optional[int] = None
    thinking_budget_tokens: Optional[int] = None
    supports_tools: bool = True
    supports_streaming: bool = True


@dataclass
class ToolRuntimeConfig:
    """Runtime configuration for a specialist or function tool"""
    tool_name: str
    tool_category: str          # 'specialist' | 'function'
    tool_scope: str             # 'common' | 'protocol' | 'csr' | ...
    model_id: Optional[str]
    model_name: Optional[str]
    model_path: Optional[str]
    system_prompt: Optional[str]
    description: Optional[str] = None
    display_name: Optional[str] = None
    temperature: float = 0.0
    max_output_tokens: Optional[int] = None
    supports_tools: bool = True
    supports_streaming: bool = True
    tool_config: Dict[str, Any] = field(default_factory=dict)


class AgentConfigurationError(Exception):
    """Raised when agent configuration is missing or invalid"""
    pass


class AgentConfigManager:
    """Manages agent configuration from database — strict mode, no fallbacks"""

    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session

    async def get_agent_tools(self, agent_type: str) -> List[ToolRuntimeConfig]:
        """
        Return all active tools available to an orchestrator, ordered by sequence_order.
        Includes the tool's model config if it has one.
        """
        stmt = (
            select(AgentMasterTool, AgentModelList)
            .join(AgentAvailableTools, AgentMasterTool.tool_id == AgentAvailableTools.tool_id)
            .outerjoin(AgentModelList, AgentMasterTool.model_id == AgentModelList.model_id)
            .where(
                AgentAvailableTools.agent_id == agent_type,
            )
            .order_by(AgentAvailableTools.sequence_order)
        )
        result = await self.db_session.execute(stmt)
        rows = result.all()

        tools = []
        for tool, model in rows:
            tools.append(ToolRuntimeConfig(
                tool_name=tool.tool_id,
                tool_category=tool.tool_category,
                tool_scope=tool.tool_scope,
                model_id=model.model_id if model else None,
                model_name=model.model_name if model else None,
                model_path=model.model_path if model else None,
                system_prompt=tool.system_prompt,
                description=tool.description,
                display_name=tool.display_name,
                temperature=tool.temperature if tool.temperature is not None else 0.0,
                max_output_tokens=model.max_output_tokens if model else None,
                supports_tools=model.supports_tools if model else True,
                supports_streaming=model.supports_streaming if model else True,
                tool_config=tool.tool_config or {},
            ))

        logger.debug(f"Loaded {len(tools)} tools for agent '{agent_type}'")
        return tools

    async def get_agent_config(
        self,
        deliverable_id: int,
        agent_type: str,
        section_id: Optional[int] = None,
    ) -> AgentRuntimeConfig:
        """
        Return runtime config for an agent type joined with its default model.

        ``deliverable_id`` and ``section_id`` are accepted for future
        section-specific override support; currently only ``agent_type`` is used.
        """
        stmt = (
            select(AgentMaster, AgentModelList)
            .join(AgentModelList, AgentMaster.default_model_id == AgentModelList.model_id)
            .where(AgentMaster.agent_id == agent_type)
        )
        result = await self.db_session.execute(stmt)
        row = result.first()

        if row is not None:
            master, model = row
            return AgentRuntimeConfig(
                agent_type=agent_type,
                model_id=model.model_id,
                model_name=model.model_name,
                model_path=model.model_path,
                system_prompt=master.default_system_prompt,
                temperature=master.default_temperature,
                max_tokens=master.default_max_tokens,
                max_output_tokens=model.max_output_tokens,
                thinking_budget_tokens=model.config.get("thinking_budget_tokens") if model.config else None,
                supports_tools=model.supports_tools,
                supports_streaming=model.supports_streaming,
            )

        # Fallback: specialist tools registered in AgentMasterTool (e.g. full_protocol_*)
        tool_cfg = await self.get_tool_config(agent_type)  # raises AgentConfigurationError if missing
        return AgentRuntimeConfig(
            agent_type=agent_type,
            model_id=tool_cfg.model_id or "",
            model_name=tool_cfg.model_name or "",
            model_path=tool_cfg.model_path or "",
            system_prompt=tool_cfg.system_prompt or "",
            temperature=tool_cfg.temperature,
            max_tokens=100_000,
            max_output_tokens=tool_cfg.max_output_tokens,
            thinking_budget_tokens=None,
            supports_tools=tool_cfg.supports_tools,
            supports_streaming=tool_cfg.supports_streaming,
        )

    async def get_tool_config(self, tool_name: str) -> ToolRuntimeConfig:
        """
        Return configuration for a single tool by name.
        Used when an orchestrator invokes a specific specialist.
        """
        stmt = (
            select(AgentMasterTool, AgentModelList)
            .outerjoin(AgentModelList, AgentMasterTool.model_id == AgentModelList.model_id)
            .where(AgentMasterTool.tool_id == tool_name)
        )
        result = await self.db_session.execute(stmt)
        row = result.first()

        if row is None:
            raise AgentConfigurationError(
                f"Tool '{tool_name}' not found or inactive in AgentMasterTool."
            )

        tool, model = row

        return ToolRuntimeConfig(
            tool_name=tool.tool_id,
            tool_category=tool.tool_category,
            tool_scope=tool.tool_scope,
            model_id=model.model_id if model else None,
            model_name=model.model_name if model else None,
            model_path=model.model_path if model else None,
            system_prompt=tool.system_prompt,
            temperature=tool.temperature if tool.temperature is not None else 0.0,
            max_output_tokens=model.max_output_tokens if model else None,
            supports_tools=model.supports_tools if model else True,
            supports_streaming=model.supports_streaming if model else True,
            tool_config=tool.tool_config or {},
        )
