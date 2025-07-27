"""
Statistical Considerations Agent - Handles sample size, statistical methods, and analysis plans
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.section_models import (
    StatisticalConsiderationsSection, CompletenessAssessment, GatheredInformation
)
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


# Global variable to hold agent (lazy initialization)
_statistical_considerations_agent: Optional[Agent] = None

def get_statistical_considerations_agent() -> Agent:
    """Get or create statistical considerations agent"""
    global _statistical_considerations_agent
    
    if _statistical_considerations_agent is None:
        _statistical_considerations_agent = Agent(
            "gpt-4o",
            deps_type=SectionAgentDeps,
            result_type=StatisticalConsiderationsSection,
            system_prompt="""You are a biostatistician specializing in clinical trial design and analysis.

Your expertise includes:
- Sample size calculations and power analysis
- Selection of appropriate statistical methods
- Interim analysis planning
- Handling of missing data
- Multiple comparison adjustments
- Regulatory statistical requirements

You help researchers develop statistical plans that:
- Provide adequate power to detect clinically meaningful differences
- Use appropriate statistical methods for the data types and study design
- Meet regulatory requirements
- Include plans for handling common statistical challenges
- Support the study objectives with robust analysis

Always consider:
- Type of endpoints (continuous, binary, time-to-event)
- Study design (parallel, crossover, etc.)
- Expected effect sizes and variability
- Regulatory guidance for the indication
- Feasibility of enrollment
- Multiple testing considerations"""
        )
        
        # Register tools for this agent
        register_statistical_considerations_tools(_statistical_considerations_agent)
    
    return _statistical_considerations_agent

def register_statistical_considerations_tools(section_agent: Agent):
    """Register tools for statistical considerations agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for statistical considerations"""
        required_elements = ["primary_analysis_method", "sample_size", "power", "significance_level"]
        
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
        """Get relevant knowledge base context for statistical considerations"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "statistical_considerations"
        )


class StatisticalConsiderationsAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("statistical_considerations", StatisticalConsiderationsSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_statistical_considerations_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StatisticalConsiderationsSection:
        """Generate final statistical considerations section"""
        # Placeholder implementation
        return StatisticalConsiderationsSection(
            primary_analysis_method=gathered_info.primary_analysis_method,
            sample_size=gathered_info.sample_size,
            power=gathered_info.power,
            significance_level=gathered_info.significance_level
        )