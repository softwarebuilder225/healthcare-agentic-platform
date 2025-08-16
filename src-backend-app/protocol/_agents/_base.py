"""
Base classes and dependencies for all protocol section agents - strict mode
"""
import logging
from typing import Any, Dict, List
from abc import ABC, abstractmethod
from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext
from sqlalchemy.ext.asyncio import AsyncSession

from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from common.models.protocol.section_models import GatheredInformation, CompletenessAssessment
from protocol._agents._agent_config import AgentConfigManager, AgentRuntimeConfig, AgentConfigurationError

logger = logging.getLogger(__name__)

class SectionAgentDeps(BaseModel):
    """Dependencies for all section agents"""
    db_session: AsyncSession
    knowledge_service: KnowledgeBaseService
    conversation_id: int
    protocol_id: int
    section_id: int
    config: AgentRuntimeConfig

    class Config:
        arbitrary_types_allowed = True


class BaseSectionAgent(ABC):
    """Base class for all section agents with strict database configuration"""
    
    def __init__(self, agent_type: str, output_type: type):
        self.agent_type = agent_type
        self.output_type = output_type
        self._agent_instance = None
    
    async def get_configured_agent(self, deps: SectionAgentDeps) -> Agent:
        """Get or create agent with strict database configuration"""
        if self._agent_instance is None:
            # Validate configuration
            if not deps.config.model_path:
                raise AgentConfigurationError(f"model_path is required for {self.agent_type} agent")
            if not deps.config.system_prompt:
                raise AgentConfigurationError(f"system_prompt is required for {self.agent_type} agent")
            
            self._agent_instance = Agent(
                model=deps.config.model_path,
                output_type=self.output_type,
                system_prompt=deps.config.system_prompt,
                deps_type=SectionAgentDeps
            )
            
            # Register common tools first
            self._register_common_tools()
            
            # Then register section-specific tools
            await self._register_section_tools()
            
            logger.info(
                f"Initialized {self.agent_type} agent with model: {deps.config.model_name} "
                f"(ID: {deps.config.model_id})"
            )
        
        return self._agent_instance
    
    def _register_common_tools(self):
        """Register common tools available to all agents"""
        
        @self._agent_instance.tool
        async def assess_section_completeness(
            ctx: RunContext[SectionAgentDeps],
            gathered_info: Dict[str, Any] = Field(
                description="Dictionary containing protocol information gathered so far"
            )
        ) -> CompletenessAssessment:
            """Evaluate completeness of gathered information and determine if section can be finalized"""
            required_elements = self._get_required_elements()
            
            completeness = {}
            for element in required_elements:
                completeness[element] = element in gathered_info and bool(gathered_info[element])
            
            score = sum(completeness.values()) / len(required_elements) if required_elements else 0
            missing = [k for k, v in completeness.items() if not v]
            
            return CompletenessAssessment(
                completeness=completeness,
                score=score,
                missing_elements=missing,
                ready_to_finalize=score >= 0.8,
                recommendations=[f"Please provide information about {element}" for element in missing]
            )
        
        @self._agent_instance.tool
        async def get_knowledge_context(
            ctx: RunContext[SectionAgentDeps]
        ) -> Dict[str, Any]:
            """Retrieve relevant scientific literature and regulatory guidance"""
            try:
                return await ctx.deps.knowledge_service.get_knowledge_context(
                    ctx.deps.protocol_id,
                    self.agent_type
                )
            except Exception as e:
                logger.error(f"Error getting knowledge context: {e}")
                return {"status": "error", "message": str(e)}
    
    @abstractmethod
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment - implemented by subclasses"""
        pass
    
    @abstractmethod
    async def _register_section_tools(self):
        """Register section-specific tools - implemented by subclasses"""
        pass
    
    @abstractmethod
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ):
        """Generate final section - implemented by subclasses"""
        pass


async def create_agent_with_config(
    agent_class: BaseSectionAgent,
    db_session: AsyncSession,
    protocol_id: int,
    section_id: int,
    conversation_id: int,
    knowledge_service: KnowledgeBaseService
) -> tuple[Agent, SectionAgentDeps]:
    """Factory function to create agent with strict database configuration"""
    
    try:
        # Get configuration from database - will raise exception if not found
        config_manager = AgentConfigManager(db_session)
        config = await config_manager.get_agent_config(
            protocol_id, 
            section_id, 
            agent_class.agent_type
        )
        
        # Create dependencies
        deps = SectionAgentDeps(
            db_session=db_session,
            knowledge_service=knowledge_service,
            conversation_id=conversation_id,
            protocol_id=protocol_id,
            section_id=section_id,
            config=config
        )
        
        # Get configured agent
        agent = await agent_class.get_configured_agent(deps)
        
        return agent, deps
        
    except AgentConfigurationError:
        # Re-raise configuration errors as-is
        raise
    except Exception as e:
        logger.error(f"Error creating agent with config: {e}")
        raise AgentConfigurationError(f"Failed to create {agent_class.agent_type} agent: {str(e)}")