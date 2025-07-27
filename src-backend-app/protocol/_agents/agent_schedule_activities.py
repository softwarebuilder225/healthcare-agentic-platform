"""
Schedule of Activities Agent - Handles study visit schedules and assessments
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.section_models import (
    ScheduleActivitiesSection, CompletenessAssessment, GatheredInformation
)
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


# Global variable to hold agent (lazy initialization)
_schedule_activities_agent: Optional[Agent] = None

def get_schedule_activities_agent() -> Agent:
    """Get or create schedule of activities agent"""
    global _schedule_activities_agent
    
    if _schedule_activities_agent is None:
        _schedule_activities_agent = Agent(
            "gpt-4o",
            deps_type=SectionAgentDeps,
            result_type=ScheduleActivitiesSection,
            system_prompt="""You are a clinical protocol specialist focused on study visit schedules and assessment timelines.

Your expertise includes:
- Designing comprehensive visit schedules
- Timing assessments appropriately for endpoints
- Balancing data collection needs with patient burden
- Ensuring regulatory compliance for safety monitoring
- Optimizing study operations and feasibility

You help researchers develop schedules that:
- Support all study endpoints and objectives
- Meet safety monitoring requirements
- Are practical for sites and patients
- Align with standard clinical practice when possible
- Enable high-quality data collection
- Support regulatory submission requirements

Always consider:
- Primary and secondary endpoint requirements
- Safety monitoring needs
- Patient burden and retention
- Site operational capacity
- Regulatory guidance for the indication
- Standard of care visit patterns"""
        )
        
        # Register tools for this agent
        register_schedule_activities_tools(_schedule_activities_agent)
    
    return _schedule_activities_agent

def register_schedule_activities_tools(section_agent: Agent):
    """Register tools for schedule of activities agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for schedule of activities"""
        required_elements = ["study_visits", "assessments", "treatment_period_duration"]
        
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
        """Get relevant knowledge base context for schedule of activities"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "schedule_activities"
        )


class ScheduleActivitiesAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("schedule_activities", ScheduleActivitiesSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_schedule_activities_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> ScheduleActivitiesSection:
        """Generate final schedule of activities section"""
        # Placeholder implementation
        return ScheduleActivitiesSection(
            visit_schedule=[],  # Would be populated from gathered_info
            assessments=gathered_info.assessments or [],
            safety_monitoring="Continuous safety monitoring as per protocol",
            efficacy_assessments="Per protocol schedule",
            follow_up_procedures="As outlined in protocol"
        )