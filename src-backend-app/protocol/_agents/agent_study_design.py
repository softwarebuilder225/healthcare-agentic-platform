"""
Study Design Agent - Handles overall study design and methodology
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.section_models import (
    StudyDesignSection, CompletenessAssessment, StudyType, 
    AllocationMethod, BlindingType, StudyPhase, GatheredInformation
)
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


# Global variable to hold agent (lazy initialization)
_study_design_agent: Optional[Agent] = None

def get_study_design_agent() -> Agent:
    """Get or create study design agent"""
    global _study_design_agent
    
    if _study_design_agent is None:
        _study_design_agent = Agent(
            "gpt-4o",
            deps_type=SectionAgentDeps,
            result_type=StudyDesignSection,
            system_prompt="""You are a clinical protocol specialist focused on study design and methodology.

Your expertise includes:
- Selecting appropriate study designs (randomized, open-label, etc.)
- Determining allocation methods and randomization strategies
- Designing blinding approaches when appropriate
- Structuring study phases and treatment periods
- Ensuring designs support study objectives
- Balancing scientific rigor with practical feasibility

You help researchers develop study designs that will:
- Answer the research question effectively
- Meet regulatory requirements
- Enable successful enrollment and execution
- Provide robust, interpretable data
- Support drug development goals

Always consider:
- Study phase and objectives
- Target indication and patient population
- Investigational agent characteristics
- Regulatory guidance and precedent
- Operational feasibility"""
        )
        
        # Register tools for this agent
        register_study_design_tools(_study_design_agent)
    
    return _study_design_agent

def register_study_design_tools(section_agent: Agent):
    """Register tools for study design agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for study design"""
        required_elements = ["study_type", "study_phase", "blinding", "allocation_method", "treatment_duration"]
        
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
        """Get relevant knowledge base context for study design"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "study_design"
        )
    
    @section_agent.tool
    async def suggest_study_design(
        ctx: RunContext[SectionAgentDeps],
        study_phase: str,
        indication: str
    ) -> Dict[str, Any]:
        """Suggest appropriate study design based on phase and indication"""
        
        if study_phase.lower() in ["phase i", "phase 1"]:
            return {
                "study_type": "Single-arm, open-label",
                "allocation_method": "Non-randomized",
                "blinding": "Open-label",
                "rationale": "Phase I studies typically focus on safety and dose-finding"
            }
        elif study_phase.lower() in ["phase ii", "phase 2"]:
            return {
                "study_type": "Single-arm or randomized",
                "allocation_method": "May be randomized",
                "blinding": "Open-label or single-blind",
                "rationale": "Phase II studies assess efficacy, may include control arm"
            }
        else:  # Phase III
            return {
                "study_type": "Randomized controlled trial",
                "allocation_method": "Randomized",
                "blinding": "Double-blind preferred",
                "rationale": "Phase III studies require robust comparison to standard of care"
            }


class StudyDesignAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("study_design", StudyDesignSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_study_design_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StudyDesignSection:
        """Generate final study design section"""
        # Placeholder implementation
        return StudyDesignSection(
            study_type=StudyType.RANDOMIZED_CONTROLLED,
            study_phase=StudyPhase.PHASE_II,
            allocation_method=AllocationMethod.RANDOMIZED,
            blinding_type=BlindingType.OPEN_LABEL,
            number_of_arms=1,
            treatment_duration=gathered_info.treatment_period_duration or "Until progression",
            follow_up_duration="30 days post-treatment",
            study_population=gathered_info.target_population,
            sample_size_justification=f"Sample size of {gathered_info.sample_size} based on statistical considerations"
        )