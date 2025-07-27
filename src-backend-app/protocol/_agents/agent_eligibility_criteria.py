"""
Eligibility Criteria Agent - Handles inclusion and exclusion criteria
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.section_models import (
    EligibilityCriteriaSection, CompletenessAssessment, AgeRange, GatheredInformation
)
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent



# Global variable to hold agent (lazy initialization)
_eligibility_criteria_agent: Optional[Agent] = None

def get_eligibility_criteria_agent() -> Agent:
    """Get or create eligibility criteria agent"""
    global _eligibility_criteria_agent
    
    if _eligibility_criteria_agent is None:
        _eligibility_criteria_agent = Agent(
            "gpt-4o",
            deps_type=SectionAgentDeps,
            result_type=EligibilityCriteriaSection,
            system_prompt="""You are a clinical protocol specialist focused on patient eligibility criteria.

Your expertise includes:
- Defining appropriate inclusion and exclusion criteria
- Balancing study feasibility with scientific rigor  
- Ensuring patient safety considerations
- Understanding regulatory requirements for patient populations
- Considering enrollment feasibility and timeline

You help researchers develop eligibility criteria that will:
- Ensure patient safety
- Enable enrollment of an appropriate study population
- Support the study objectives
- Meet regulatory expectations
- Allow for feasible recruitment

Always consider:
- Target indication and patient population
- Safety profile of investigational agents
- Standard of care considerations
- Prior therapy requirements
- Demographic and clinical characteristics needed"""
        )
        
        # Register tools for this agent
        register_eligibility_criteria_tools(_eligibility_criteria_agent)
    
    return _eligibility_criteria_agent

def register_eligibility_criteria_tools(section_agent: Agent):
    """Register tools for eligibility criteria agent"""
    
    @section_agent.tool(
        description="Evaluate completeness of gathered information and determine if eligibility criteria can be finalized"
    )
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any] = Field(
            description="Dictionary containing protocol information with keys: target_indication, target_population, age_range, inclusion_criteria, exclusion_criteria"
        )
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for eligibility criteria"""
        required_elements = ["target_indication", "target_population", "age_range", "inclusion_criteria", "exclusion_criteria"]
        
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
    
    @section_agent.tool(
        description="Retrieve relevant scientific literature and regulatory guidance for eligibility criteria development"
    )
    async def get_knowledge_context(
        ctx: RunContext[SectionAgentDeps]
    ) -> Dict[str, Any]:
        """Get relevant knowledge base context for eligibility criteria"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "eligibility_criteria"
        )
    
    @section_agent.tool(
        description="Generate evidence-based inclusion criteria appropriate for the medical indication and study phase"
    )
    async def suggest_inclusion_criteria(
        ctx: RunContext[SectionAgentDeps],
        indication: str = Field(
            description="The specific medical condition or disease being studied (e.g., 'metastatic breast cancer', 'acute myeloid leukemia')"
        ),
        study_phase: str = Field(
            description="Clinical trial phase: 'Phase I' (first-in-human, dose escalation), 'Phase II' (efficacy evaluation), 'Phase III' (confirmatory), or 'Phase IV' (post-marketing)"
        )
    ) -> List[str]:
        """Suggest inclusion criteria based on indication and phase"""
        
        base_criteria = [
            "Age ≥ 18 years",
            "Histologically or cytologically confirmed diagnosis",
            "ECOG performance status 0-1",
            "Adequate organ function",
            "Ability to provide informed consent"
        ]
        
        if "oncology" in indication.lower() or "cancer" in indication.lower():
            base_criteria.extend([
                "Measurable disease per RECIST 1.1",
                "No prior therapy with the investigational agent"
            ])
        
        return base_criteria
    
    @section_agent.tool(
        description="Generate safety-based exclusion criteria tailored to the investigational product's known risks"
    )
    async def suggest_exclusion_criteria(
        ctx: RunContext[SectionAgentDeps],
        molecule_name: str = Field(
            description="Name of the investigational drug, biologic, or medical device being studied (generic name preferred)"
        )
    ) -> List[str]:
        """Suggest exclusion criteria based on safety profile"""
        
        knowledge_context = await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "eligibility_criteria"
        )
        
        base_exclusions = [
            "Pregnant or nursing women",
            "Serious uncontrolled medical conditions",
            "Active second malignancy",
            "Known hypersensitivity to study drug",
            "Concurrent use of prohibited medications"
        ]
        
        # Add molecule-specific exclusions from safety data
        if knowledge_context.get("status") == "available":
            items = knowledge_context.get("items", [])
            safety_items = [
                item for item in items
                if "safety" in item["title"].lower() or "adverse" in item["title"].lower()
            ]
            if safety_items:
                safety_exclusions = [
                    f"History of {item['title'].lower()}" 
                    for item in safety_items[:3]
                ]
                base_exclusions.extend(safety_exclusions)
        
        return base_exclusions


class EligibilityCriteriaAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("eligibility_criteria", EligibilityCriteriaSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_eligibility_criteria_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> EligibilityCriteriaSection:
        """Generate final eligibility criteria section"""
        # Placeholder implementation
        age_range = AgeRange(
            minimum=18,
            maximum=None,
            unit="years"
        )
        
        return EligibilityCriteriaSection(
            target_population=gathered_info.target_population,
            age_range=age_range,
            inclusion_criteria=gathered_info.inclusion_criteria or [],
            exclusion_criteria=gathered_info.exclusion_criteria or [],
            special_populations=[],
            enrollment_target=gathered_info.sample_size
        )