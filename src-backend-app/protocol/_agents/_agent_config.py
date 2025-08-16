"""
Database-driven agent configuration management - No fallbacks, fail fast
"""
import logging
from typing import Dict, Any, Optional
from dataclasses import dataclass
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from common.sqlalchemy_models.protocol.agent import AgentMaster, AgentModelList
from common.sqlalchemy_models.protocol.sections import SectionAgentRelation

logger = logging.getLogger(__name__)

@dataclass
class AgentRuntimeConfig:
    """Runtime configuration for agents from database"""
    model_id: int
    model_name: str
    model_path: str
    system_prompt: str
    temperature: float
    max_tokens: int
    supports_tools: bool = True
    supports_streaming: bool = True
    additional_config: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.additional_config is None:
            self.additional_config = {}


class AgentConfigurationError(Exception):
    """Raised when agent configuration is missing or invalid"""
    pass


class AgentConfigManager:
    """Manages agent configuration from database - strict mode, no fallbacks"""
    
    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session
    
    async def get_agent_config(
        self, 
        protocol_id: int, 
        section_id: int, 
        agent_type: str
    ) -> AgentRuntimeConfig:
        """Get agent configuration from database - fail if not found"""
        
        # Try section-specific configuration first
        section_config = await self._get_section_agent_config(protocol_id, section_id, agent_type)
        if section_config:
            return section_config
        
        # Fallback to agent master configuration
        master_config = await self._get_agent_master_config(agent_type)
        if master_config:
            return master_config
        
        # No fallbacks - fail fast
        raise AgentConfigurationError(
            f"No configuration found for agent_type '{agent_type}' in protocol {protocol_id}, section {section_id}. "
            f"Please ensure the agent is properly configured in the database."
        )
    
    async def _get_section_agent_config(
        self, protocol_id: int, section_id: int, agent_type: str
    ) -> Optional[AgentRuntimeConfig]:
        """Get section-specific agent configuration"""
        try:
            stmt = (
                select(SectionAgentRelation)
                .options(
                    selectinload(SectionAgentRelation.agent_master).selectinload(AgentMaster.default_model),
                    selectinload(SectionAgentRelation.model)
                )
                .join(AgentMaster)
                .where(
                    SectionAgentRelation.protocol_id == protocol_id,
                    SectionAgentRelation.section_id == section_id,
                    AgentMaster.agent_type == agent_type,
                    SectionAgentRelation.is_primary == True
                )
            )
            result = await self.db_session.execute(stmt)
            relation = result.scalar_one_or_none()
            
            if not relation:
                return None
            
            # Use section-specific model or fallback to agent master's default
            model = relation.model or relation.agent_master.default_model
            
            if not model:
                raise AgentConfigurationError(
                    f"No model configured for agent_type '{agent_type}' in protocol {protocol_id}, section {section_id}. "
                    f"Please configure a model in SectionAgentRelation or AgentMaster."
                )
            
            if not relation.agent_master.default_system_prompt and not relation.system_prompt:
                raise AgentConfigurationError(
                    f"No system prompt configured for agent_type '{agent_type}'. "
                    f"Please set default_system_prompt in AgentMaster or system_prompt in SectionAgentRelation."
                )
            
            return AgentRuntimeConfig(
                model_id=model.id,
                model_name=model.model_name,
                model_path=model.model_path,
                system_prompt=(
                    relation.system_prompt or 
                    relation.agent_master.default_system_prompt
                ),
                temperature=(
                    relation.temperature if relation.temperature is not None 
                    else relation.agent_master.default_temperature
                ),
                max_tokens=(
                    relation.max_tokens or 
                    relation.agent_master.default_max_tokens
                ),
                supports_tools=model.supports_tools,
                supports_streaming=model.supports_streaming,
                additional_config={
                    **(relation.agent_master.agent_config or {}),
                    **(relation.instance_config or {})
                }
            )
            
        except Exception as e:
            if isinstance(e, AgentConfigurationError):
                raise
            logger.error(f"Error getting section agent config: {e}")
            return None
    
    async def _get_agent_master_config(self, agent_type: str) -> Optional[AgentRuntimeConfig]:
        """Get agent master configuration"""
        try:
            stmt = (
                select(AgentMaster)
                .options(selectinload(AgentMaster.default_model))
                .where(
                    AgentMaster.agent_type == agent_type,
                    AgentMaster.is_active == True
                )
            )
            result = await self.db_session.execute(stmt)
            master = result.scalar_one_or_none()
            
            if not master:
                raise AgentConfigurationError(
                    f"No active AgentMaster found for agent_type '{agent_type}'. "
                    f"Please create an AgentMaster record in the database."
                )
            
            model = master.default_model
            if not model:
                raise AgentConfigurationError(
                    f"No default model configured for AgentMaster with agent_type '{agent_type}'. "
                    f"Please set default_model_id in AgentMaster."
                )
            
            if not master.default_system_prompt:
                raise AgentConfigurationError(
                    f"No system prompt configured for AgentMaster with agent_type '{agent_type}'. "
                    f"Please set default_system_prompt in AgentMaster."
                )
            
            return AgentRuntimeConfig(
                model_id=model.id,
                model_name=model.model_name,
                model_path=model.model_path,
                system_prompt=master.default_system_prompt,
                temperature=master.default_temperature,
                max_tokens=master.default_max_tokens,
                supports_tools=model.supports_tools,
                supports_streaming=model.supports_streaming,
                additional_config=master.agent_config or {}
            )
            
        except Exception as e:
            if isinstance(e, AgentConfigurationError):
                raise
            logger.error(f"Error getting agent master config: {e}")
            return None