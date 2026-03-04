"""
Agent Registry - Master coordinator for all protocol section agents
Contains base classes and factory for all agents
"""
from typing import Dict, Optional, Any
from pydantic import BaseModel
from pydantic_ai import RunContext
from sqlalchemy.ext.asyncio import AsyncSession

from my_trials._util.utils_knowledge_base import KnowledgeBaseService
from _agents._agent_config import AgentRuntimeConfig

from _agents._base import SectionAgentDeps, BaseSectionAgent

# Import all individual agents (after base classes are defined)
# Protocol agents
from _agents.protocol.agent_conversation_summary import ConversationSummaryAgent
from _agents.protocol.agent_objectives_endpoints import ObjectivesEndpointsAgent
from _agents.protocol.agent_eligibility_criteria import EligibilityCriteriaAgent
from _agents.protocol.agent_study_design import StudyDesignAgent
from _agents.protocol.agent_study_intervention import StudyInterventionAgent
from _agents.protocol.agent_schedule_activities import ScheduleActivitiesAgent
from _agents.protocol.agent_statistical_consideration import StatisticalConsiderationsAgent
from _agents.kb_research_agent.agent_kb_research_agent import KBResearchAgent
from _agents.protocol.agent_protocol_generation import ProtocolGenerationAgent

# CSR agents
from _agents.csr.agent_synopsis import SynopsisAgent
from _agents.csr.agent_introduction import IntroductionAgent
from _agents.csr.agent_study_objectives import StudyObjectivesAgent
from _agents.csr.agent_investigational_plan import InvestigationalPlanAgent
from _agents.csr.agent_study_patients import StudyPatientsAgent
from _agents.csr.agent_efficacy_evaluation import EfficacyEvaluationAgent
from _agents.csr.agent_safety_evaluation import SafetyEvaluationAgent
from _agents.csr.agent_discussion_conclusions import DiscussionConclusionsAgent


class SectionAgentFactory:
    """Factory for creating section agents"""
    
    @staticmethod
    def get_agent_class(section_type: str) -> BaseSectionAgent:
        """Get the appropriate agent class for a section type"""
        agents = {
            # Protocol agents
            "objectives_endpoints": ObjectivesEndpointsAgent,
            "study_design": StudyDesignAgent,
            "eligibility_criteria": EligibilityCriteriaAgent,
            "study_intervention": StudyInterventionAgent,
            "schedule_activities": ScheduleActivitiesAgent,
            "statistical_considerations": StatisticalConsiderationsAgent,
            "kb_research_agent": KBResearchAgent,
            "conversation_summary": ConversationSummaryAgent,
            "generate_protocol": ProtocolGenerationAgent,
            
            # CSR agents
            "csr_synopsis": SynopsisAgent,
            "csr_introduction": IntroductionAgent,
            "csr_study_objectives": StudyObjectivesAgent,
            "csr_investigational_plan": InvestigationalPlanAgent,
            "csr_study_patients": StudyPatientsAgent,
            "csr_efficacy_evaluation": EfficacyEvaluationAgent,
            "csr_safety_evaluation": SafetyEvaluationAgent,
            "csr_discussion_conclusions": DiscussionConclusionsAgent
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
    def create_knowledge_agent() -> KBResearchAgent:
        """Create a dedicated knowledge base agent"""
        return KBResearchAgent()
    
    @staticmethod
    def create_protocol_generation_agent() -> ProtocolGenerationAgent:
        """Create a dedicated protocol generation agent"""
        return ProtocolGenerationAgent()

    @staticmethod
    def get_all_section_types() -> list[str]:
        """Get all available section types"""
        return [
            # Protocol sections
            "objectives_endpoints",
            "study_design", 
            "eligibility_criteria",
            "study_intervention",
            "schedule_activities",
            "statistical_considerations",
            "kb_research_agent",
            "conversation_summary",
            "generate_protocol",
            
            # CSR sections
            "csr_synopsis",
            "csr_introduction",
            "csr_study_objectives",
            "csr_investigational_plan",
            "csr_study_patients",
            "csr_efficacy_evaluation",
            "csr_safety_evaluation",
            "csr_discussion_conclusions"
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
    def get_csr_section_types() -> list[str]:
        """Get CSR section types"""
        return [
            "csr_synopsis",
            "csr_introduction",
            "csr_study_objectives",
            "csr_investigational_plan",
            "csr_study_patients",
            "csr_efficacy_evaluation",
            "csr_safety_evaluation",
            "csr_discussion_conclusions"
        ]
    
    @staticmethod
    def is_valid_section_type(section_type: str) -> bool:
        """Check if a section type is valid"""
        return section_type in SectionAgentFactory.get_all_section_types()
    
    @staticmethod
    def is_core_section_type(section_type: str) -> bool:
        """Check if a section type is a core protocol section"""
        return section_type in SectionAgentFactory.get_core_section_types()