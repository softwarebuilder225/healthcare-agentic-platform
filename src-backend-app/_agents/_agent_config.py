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
    DeliverableAgentAssignment, AgentModelList,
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

    async def get_orchestrator_config(self, deliverable_id: int) -> AgentRuntimeConfig:
        """
        Return the orchestrator config for a deliverable.

        Resolution order:
          1. DeliverableAgentAssignment  (per-deliverable override)
          2. AgentMaster default_model_id / default_system_prompt

        The system prompt is ALWAYS read live from AgentMaster — never copied.
        """
        # 1. Look up the assignment row (may have model/temperature overrides)
        assignment_stmt = (
            select(DeliverableAgentAssignment)
            .where(
                DeliverableAgentAssignment.deliverable_id == deliverable_id,
            )
        )
        result = await self.db_session.execute(assignment_stmt)
        assignment = result.scalar_one_or_none()

        if assignment is None:
            raise AgentConfigurationError(
                f"No active DeliverableAgentAssignment for deliverable_id={deliverable_id}. "
                "Create one via the deliverable_agent_defaults flow."
            )

        agent_type = assignment.agent_id

        # 2. Fetch AgentMaster + its default model in one join
        master_stmt = (
            select(AgentMaster, AgentModelList)
            .outerjoin(AgentModelList, AgentMaster.default_model_id == AgentModelList.model_id)
            .where(AgentMaster.agent_id == agent_type)
        )
        result = await self.db_session.execute(master_stmt)
        row = result.first()

        if row is None:
            raise AgentConfigurationError(
                f"AgentMaster '{agent_type}' not found or inactive."
            )

        master, default_model = row

        # 3. Resolve model — per-deliverable override wins
        model = default_model
        if assignment.model_override_id:
            override_result = await self.db_session.execute(
                select(AgentModelList).where(AgentModelList.model_id == assignment.model_override_id)
            )
            override_model = override_result.scalar_one_or_none()
            if override_model:
                model = override_model

        if model is None:
            raise AgentConfigurationError(
                f"No model configured for AgentMaster '{agent_type}'. "
                "Set default_model_id on AgentMaster or model_override_id on DeliverableAgentAssignment."
            )

        if not master.default_system_prompt:
            raise AgentConfigurationError(
                f"AgentMaster '{agent_type}' has no default_system_prompt. "
                "Update the record via the admin initialize endpoint."
            )

        temperature = (
            assignment.temperature_override
            if assignment.temperature_override is not None
            else master.default_temperature
        )

        return AgentRuntimeConfig(
            agent_type=agent_type,
            model_id=model.model_id,
            model_name=model.model_name,
            model_path=model.model_path,
            system_prompt=master.default_system_prompt,
            temperature=temperature,
            max_tokens=master.default_max_tokens,
            max_output_tokens=model.max_output_tokens,
            supports_tools=model.supports_tools,
            supports_streaming=model.supports_streaming,
        )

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
                temperature=tool.temperature if tool.temperature is not None else 0.0,
                max_output_tokens=model.max_output_tokens if model else None,
                supports_tools=model.supports_tools if model else True,
                supports_streaming=model.supports_streaming if model else True,
                tool_config=tool.tool_config or {},
            ))

        logger.debug(f"Loaded {len(tools)} tools for agent '{agent_type}'")
        return tools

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
