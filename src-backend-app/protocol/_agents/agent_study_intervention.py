"""
Study Intervention Agent - Handles treatment interventions and dosing
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.section_models import (
    StudyInterventionSection, CompletenessAssessment, GatheredInformation
)
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


# Global variable to hold agent (lazy initialization)
_study_intervention_agent: Optional[Agent] = None

def get_study_intervention_agent() -> Agent:
    """Get or create study intervention agent"""
    global _study_intervention_agent
    
    if _study_intervention_agent is None:
        _study_intervention_agent = Agent(
            "gpt-4o",
            deps_type=SectionAgentDeps,
            result_type=StudyInterventionSection,
            system_prompt="""You are a clinical protocol specialist focused on study interventions and treatment regimens.

Your expertise includes:
- Defining investigational and control treatments
- Establishing appropriate dosing regimens
- Designing dose modification schemas
- Planning concomitant medication guidelines
- Ensuring treatment safety and feasibility

You help researchers develop intervention plans that:
- Are based on preclinical and clinical data
- Follow established dosing principles
- Include appropriate safety monitoring
- Allow for dose modifications when needed
- Consider drug-drug interactions
- Support the study objectives

Always consider:
- Available pharmacology and safety data
- Prior clinical experience with the agent
- Target indication requirements
- Patient safety and tolerability
- Practical administration considerations"""
        )
        
        # Register tools for this agent
        register_study_intervention_tools(_study_intervention_agent)
    
    return _study_intervention_agent

def register_study_intervention_tools(section_agent: Agent):
    """Register tools for study intervention agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for study intervention"""
        required_elements = ["investigational_product", "dosing_regimen", "administration_route", "treatment_duration"]
        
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
    
    @section_agent.tool
    async def get_knowledge_context(
        ctx: RunContext[SectionAgentDeps]
    ) -> Dict[str, Any]:
        """Get relevant knowledge base context for study intervention"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "study_intervention"
        )


class StudyInterventionAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("study_intervention", StudyInterventionSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_study_intervention_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StudyInterventionSection:
        """Generate final study intervention section"""
        # Placeholder implementation
        return StudyInterventionSection(
            investigational_products=[],  # Would be populated from gathered_info
            control_treatments=[],
            dosing_regimen="As specified in protocol",
            administration_details="As per protocol procedures",
            dose_modifications="Per protocol-defined criteria",
            concomitant_medications="As outlined in protocol",
            treatment_compliance="Monitored per protocol requirements"
        )