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
from _agents.protocol.agent_objectives_endpoints import ObjectivesEndpointsAgent
from _agents.protocol.agent_eligibility_criteria import EligibilityCriteriaAgent
from _agents.protocol.agent_study_design import StudyDesignAgent
from _agents.protocol.agent_study_intervention import StudyInterventionAgent
from _agents.protocol.agent_schedule_activities import ScheduleActivitiesAgent
from _agents.protocol.agent_statistical_consideration import StatisticalConsiderationsAgent
from _agents.kb_research_agent.agent_kb_research_agent import KBResearchAgent, KB_RESEARCH_AGENT_TYPE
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

# Common agents (utilities and background agents)
from _agents._common.conversation_summary.agent_conversation_summary import ConversationSummaryAgent

# Generate pipeline agents (DB-driven batch generation, not chat-based)
from _agents._common.generate.generate_doc_agent import GenerateDocAgent, GenerateDocAgentDeps, make_doc_section_deps, GENERATE_DOC_AGENT_TYPE
from _agents._common.generate.generation_planner import (
    GenerateDocPlannerAgent,
    GenerationPlan,
    make_planner_deps,
    PLANNING_AGENT_TYPE,
)
from _agents._common.generate.generate_existing_doc_agent import (
    GenerateExistingDocAgent,
    ExistingDocPlan,
    make_existing_doc_planner_deps,
    EXISTING_DOC_PLANNER_AGENT_TYPE,
)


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
    def create_knowledge_agent() -> KBResearchAgent:
        """Create a dedicated knowledge base agent"""
        return KBResearchAgent()
    
    @staticmethod
    def create_protocol_generation_agent() -> ProtocolGenerationAgent:
        """Create a dedicated protocol generation agent"""
        return ProtocolGenerationAgent()
    
    @staticmethod
    def create_conversation_summary_agent() -> ConversationSummaryAgent:
        """Create a conversation summary agent (internal, for token management)"""
        return ConversationSummaryAgent()

    # ------------------------------------------------------------------
    # Generate pipeline agents
    # These use GenerateDocAgentDeps (job/pipeline context) rather than
    # SectionAgentDeps (chat context), so they don't extend BaseSectionAgent.
    # ------------------------------------------------------------------

    @staticmethod
    def create_generation_planner() -> GenerateDocPlannerAgent:
        """Create a new-document generation planner agent."""
        return GenerateDocPlannerAgent()

    @staticmethod
    def create_existing_doc_planner() -> GenerateExistingDocAgent:
        """Create an existing-document surgical-replacement planner agent."""
        return GenerateExistingDocAgent()

    @staticmethod
    def create_doc_section_agent(agent_type: str) -> GenerateDocAgent:
        """
        Create a DB-driven document section agent for the given agent_type.

        The agent_type string must match an AgentMaster.agent_type row in the
        database (e.g. ``"objectives_endpoints"``, ``"study_design"``).
        """
        return GenerateDocAgent(agent_type=agent_type)

    @staticmethod
    def get_virtual_section_types() -> list[str]:
        """Virtual sections auto-added to deliverables (not user-facing chat sections)."""
        return [
            KB_RESEARCH_AGENT_TYPE,           # "kb_research_agent"
            PLANNING_AGENT_TYPE,              # "generate_documents_planner"
            EXISTING_DOC_PLANNER_AGENT_TYPE,  # "generate_existing_documents"
            GENERATE_DOC_AGENT_TYPE,          # "generate_documents"
        ]

    @staticmethod
    def get_all_section_types() -> list[str]:
        """Get all available content section types (excludes virtual sections)."""
        return [
            # Protocol sections
            "objectives_endpoints",
            "study_design", 
            "eligibility_criteria",
            "study_intervention",
            "schedule_activities",
            "statistical_considerations",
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
        """Check if a section type is valid (content or virtual)"""
        return (
            section_type in SectionAgentFactory.get_all_section_types()
            or section_type in SectionAgentFactory.get_virtual_section_types()
        )
    
    @staticmethod
    def is_core_section_type(section_type: str) -> bool:
        """Check if a section type is a core protocol section"""
        return section_type in SectionAgentFactory.get_core_section_types()