"""
Base classes and utilities for section agents
"""
import logging
from abc                                    import ABC, abstractmethod
from typing                                 import Dict, List, Any
from pydantic_ai                            import Agent, RunContext
from pydantic                               import BaseModel, Field, ConfigDict
from sqlalchemy.ext.asyncio                 import AsyncSession

from common.models.protocol.section_models  import CompletenessAssessment, GatheredInformation
from common.sqlalchemy_models.protocol.chat import Conversation, ConversationMessage
from protocol._agents._agent_config         import (AgentConfigManager, AgentRuntimeConfig)
from protocol.utils.utils_knowledge_base    import KnowledgeBaseService

logger = logging.getLogger(__name__)

class SectionAgentDeps(BaseModel):
    """Dependencies for all section agents"""
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    # Services and configuration
    config: 'AgentRuntimeConfig'
    knowledge_base_service: 'KnowledgeBaseService'

class AgentConfigurationError(Exception):
    """Custom exception for agent configuration errors"""
    pass

class BaseSectionAgent(ABC):
    """Base class for all section agents with strict database configuration"""
    
    def __init__(self, agent_type: str, output_type: type):
        self.agent_type = agent_type
        self.output_type = output_type
        self._agent_instance = None
    
    async def get_configured_agent(self, deps: SectionAgentDeps) -> Agent:
        """Get a configured agent instance using database configuration"""
        if self._agent_instance is None:
            # Create Agent with correct PydanticAI parameters
            self._agent_instance = Agent(
                model=deps.config.model_path,
                output_type=self.output_type,
                system_prompt=deps.config.system_prompt,
                deps_type=SectionAgentDeps
            )
            
            # Register common and section-specific tools
            await self.register_tools()
        
        return self._agent_instance

    @abstractmethod
    async def register_tools(self):
        """Register tools specific to this agent"""
        pass

    @abstractmethod
    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of section content"""
        pass

    @abstractmethod 
    async def extract_information(self, content: str) -> GatheredInformation:
        """Extract structured information from content"""
        pass

    @abstractmethod
    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to content"""
        pass

    @abstractmethod
    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate content against requirements"""
        pass

    async def get_knowledge_context(self, query: str, deps: SectionAgentDeps) -> str:
        """Get relevant knowledge base context"""
        try:
            context = await deps.knowledge_base_service.get_knowledge_context(
                query=query,
                max_results=5
            )
            return context
        except Exception as e:
            logger.error(f"Error getting knowledge context: {str(e)}")
            return ""


async def create_agent_with_config(
    agent_instance: BaseSectionAgent,
    db_session: AsyncSession,
    protocol_id: int,
    section_id: int,
    knowledge_base_service: 'KnowledgeBaseService' = None  # Added optional knowledge_base_service parameter
) -> tuple[Agent, SectionAgentDeps]:
    """Create a section agent with database configuration - strict mode only"""
    try:
        logger.info(f"Creating agent with config for protocol_id={protocol_id}, section_id={section_id}, agent_type={agent_instance.agent_type}")
        
        # Get configuration from database
        config_manager = AgentConfigManager(db_session)
        config = await config_manager.get_agent_config(
            protocol_id, section_id, agent_instance.agent_type
        )
        
        if not config:
            raise AgentConfigurationError(
                f"No configuration found for agent_type '{agent_instance.agent_type}' "
                f"in protocol {protocol_id}, section {section_id}"
            )
        
        # Create dependencies
        deps = SectionAgentDeps(
            config=config,
            knowledge_base_service=knowledge_base_service
        )
        
        # Configure the agent
        agent = await agent_instance.get_configured_agent(deps)
        
        logger.info(f"Successfully created agent with model {config.model_name}")
        return agent, deps
        
    except Exception as e:
        logger.error(f"Error creating agent with config: {str(e)}")
        raise AgentConfigurationError(f"Failed to create agent: {str(e)}")