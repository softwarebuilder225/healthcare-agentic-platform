"""
Objectives & Endpoints Agent - Handles study objectives and endpoint definitions
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.section_models import (
    ObjectivesEndpointsSection, CompletenessAssessment, 
    ObjectiveEndpoint, EndpointType, GatheredInformation
)
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


# Global variable to hold agent (lazy initialization)
_objectives_endpoints_agent: Optional[Agent] = None

def get_objectives_endpoints_agent() -> Agent:
    """Get or create objectives and endpoints agent"""
    global _objectives_endpoints_agent
    
    if _objectives_endpoints_agent is None:
        _objectives_endpoints_agent = Agent(
            "gpt-4o",
            deps_type=SectionAgentDeps,
            result_type=ObjectivesEndpointsSection,
            system_prompt="""You are a clinical protocol specialist focused on study objectives and endpoints.

Your expertise includes:
- Defining primary and secondary objectives for clinical trials
- Selecting appropriate primary and secondary endpoints
- Ensuring endpoints are measurable, relevant, and feasible
- Aligning objectives with regulatory requirements
- Understanding endpoint validation and clinical significance

You help researchers develop clear, achievable study objectives and select endpoints that will provide meaningful data to support regulatory submissions and clinical decision-making.

Always consider:
- Study phase and indication
- Regulatory guidance for the indication
- Feasibility of measurement
- Clinical relevance
- Statistical considerations"""
        )
        
        # Register tools for this agent
        register_objectives_endpoints_tools(_objectives_endpoints_agent)
    
    return _objectives_endpoints_agent

def register_objectives_endpoints_tools(section_agent: Agent):
    """Register tools for objectives and endpoints agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for objectives and endpoints"""
        required_elements = ["primary_objectives", "primary_endpoints", "indication", "study_phase", "target_population"]
        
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
        """Get relevant knowledge base context for objectives and endpoints"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "objectives_endpoints"
        )
    
    @section_agent.tool
    async def suggest_primary_endpoints(
        ctx: RunContext[SectionAgentDeps],
        indication: str,
        study_phase: str
    ) -> List[str]:
        """Suggest appropriate primary endpoints based on indication and phase"""
        
        knowledge_context = await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "objectives_endpoints"
        )
        
        # Base suggestions by phase
        if study_phase.lower() in ["phase i", "phase 1"]:
            base_endpoints = [
                "Maximum tolerated dose (MTD)",
                "Dose-limiting toxicities (DLTs)",
                "Safety and tolerability",
                "Pharmacokinetic parameters"
            ]
        elif study_phase.lower() in ["phase ii", "phase 2"]:
            base_endpoints = [
                "Objective response rate (ORR)",
                "Progression-free survival (PFS)",
                "Duration of response (DOR)",
                "Disease control rate (DCR)"
            ]
        else:  # Phase III
            base_endpoints = [
                "Overall survival (OS)",
                "Progression-free survival (PFS)",
                "Quality of life measures"
            ]
        
        return base_endpoints
    
    @section_agent.tool
    async def validate_endpoint_feasibility(
        ctx: RunContext[SectionAgentDeps],
        endpoints: List[str],
        study_duration: str
    ) -> Dict[str, Any]:
        """Validate if endpoints are feasible within study timeframe"""
        
        feasibility_assessment = {}
        for endpoint in endpoints:
            if "survival" in endpoint.lower():
                feasibility_assessment[endpoint] = {
                    "feasible": "long-term" in study_duration.lower() or "24 month" in study_duration.lower(),
                    "recommendation": "Consider if study duration allows for meaningful survival analysis"
                }
            elif "response" in endpoint.lower():
                feasibility_assessment[endpoint] = {
                    "feasible": True,
                    "recommendation": "Ensure imaging schedule allows for response assessment"
                }
            else:
                feasibility_assessment[endpoint] = {
                    "feasible": True,
                    "recommendation": "Standard endpoint, generally feasible"
                }
        
        return feasibility_assessment


class ObjectivesEndpointsAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("objectives_endpoints", ObjectivesEndpointsSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_objectives_endpoints_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> ObjectivesEndpointsSection:
        """Generate final objectives and endpoints section"""
        # Placeholder implementation
        primary_objective = ObjectiveEndpoint(
            description=gathered_info.primary_objectives,
            type=EndpointType.PRIMARY,
            measurement_timepoint="As specified in protocol",
            statistical_plan="As detailed in statistical section"
        )
        
        return ObjectivesEndpointsSection(
            primary_objective=primary_objective,
            secondary_objectives=[],  # Would be populated based on gathered_info
            exploratory_objectives=[],
            primary_endpoints=[primary_objective],
            secondary_endpoints=[],
            exploratory_endpoints=[]
        )