"""
Agent Registry - Master coordinator for all protocol section agents
Contains base classes and factory for all agents
"""
from typing import Dict, Optional, Any
from pydantic import BaseModel
from pydantic_ai import RunContext
from sqlalchemy.ext.asyncio import AsyncSession

from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from common.models.protocol.section_models import GatheredInformation
from protocol._agents._agent_config import AgentRuntimeConfig

from protocol._agents._base import SectionAgentDeps, BaseSectionAgent

# Import all individual agents (after base classes are defined)
from protocol._agents.agent_conversation_summary import ConversationSummaryAgent
from protocol._agents.agent_objectives_endpoints import ObjectivesEndpointsAgent
from protocol._agents.agent_eligibility_criteria import EligibilityCriteriaAgent
from protocol._agents.agent_study_design import StudyDesignAgent
from protocol._agents.agent_study_intervention import StudyInterventionAgent
from protocol._agents.agent_schedule_activities import ScheduleActivitiesAgent
from protocol._agents.agent_statistical_consideration import StatisticalConsiderationsAgent
from protocol._agents.agent_knowledge_base import KnowledgeBaseAgent


class SectionAgentFactory:
    """Factory for creating section agents"""
    
    @staticmethod
    def get_agent_class(section_type: str) -> BaseSectionAgent:
        """Get the appropriate agent class for a section type"""
        agents = {
            "objectives_endpoints": ObjectivesEndpointsAgent,
            "study_design": StudyDesignAgent,
            "eligibility_criteria": EligibilityCriteriaAgent,
            "study_intervention": StudyInterventionAgent,
            "schedule_activities": ScheduleActivitiesAgent,
            "statistical_considerations": StatisticalConsiderationsAgent,
            "knowledge_base": KnowledgeBaseAgent,
            "conversation_summary": ConversationSummaryAgent
        }
        
        agent_class = agents.get(section_type)
        if not agent_class:
            raise ValueError(f"Unknown section type: {section_type}")
        
        return agent_class()
    
    @staticmethod
    def create_summary_agent() -> ConversationSummaryAgent:
        """Create a dedicated summarization agent"""
        return ConversationSummaryAgent()
    
    @staticmethod
    def create_knowledge_agent() -> KnowledgeBaseAgent:
        """Create a dedicated knowledge base agent"""
        return KnowledgeBaseAgent()
    
    @staticmethod
    def get_all_section_types() -> list[str]:
        """Get all available section types"""
        return [
            "objectives_endpoints",
            "study_design", 
            "eligibility_criteria",
            "study_intervention",
            "schedule_activities",
            "statistical_considerations",
            "knowledge_base",
            "conversation_summary"
        ]
    
    @staticmethod
    def get_core_section_types() -> list[str]:
        """Get core protocol section types (excluding utility agents)"""
        return [
            "objectives_endpoints",
            "study_design", 
            "eligibility_criteria",
            "study_intervention",
            "schedule_activities",
            "statistical_considerations"
        ]
    
    @staticmethod
    def create_dependencies(
        db_session: AsyncSession,
        knowledge_service: KnowledgeBaseService,
        conversation_id: int,
        protocol_id: int,
        section_id: int,
        config: AgentRuntimeConfig
    ) -> SectionAgentDeps:
        """Create agent dependencies with all required fields"""
        return SectionAgentDeps(
            db_session=db_session,
            knowledge_service=knowledge_service,
            conversation_id=conversation_id,
            protocol_id=protocol_id,
            section_id=section_id,
            config=config
        )
    
    @staticmethod
    def is_valid_section_type(section_type: str) -> bool:
        """Check if a section type is valid"""
        return section_type in SectionAgentFactory.get_all_section_types()
    
    @staticmethod
    def is_core_section_type(section_type: str) -> bool:
        """Check if a section type is a core protocol section"""
        return section_type in SectionAgentFactory.get_core_section_types()