"""
Objectives & Endpoints Agent - Handles primary/secondary objectives and endpoints
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    ObjectivesEndpointsSection, CompletenessAssessment, GatheredInformation
)
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class ObjectivesEndpointsAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("objectives_endpoints", ObjectivesEndpointsSection)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "primary_objective",
            "primary_endpoint", 
            "secondary_objectives",
            "secondary_endpoints",
            "exploratory_endpoints"
        ]
    
    async def _register_section_tools(self):
        """Register section-specific tools for objectives and endpoints"""
        
        @self._agent_instance.tool
        async def validate_objective_endpoint_alignment(
            ctx: RunContext[SectionAgentDeps],
            objectives: List[str] = Field(description="List of study objectives"),
            endpoints: List[str] = Field(description="List of corresponding endpoints")
        ) -> Dict[str, Any]:
            """Validate objective-endpoint alignment and suggest improvements"""
            alignment_score = min(len(objectives), len(endpoints)) / max(len(objectives), len(endpoints), 1)
            
            suggestions = []
            if len(objectives) > len(endpoints):
                suggestions.append("Consider adding endpoints to measure all stated objectives")
            elif len(endpoints) > len(objectives):
                suggestions.append("Ensure all endpoints support specific study objectives")
            
            return {
                "alignment_score": alignment_score,
                "is_well_aligned": alignment_score >= 0.8,
                "suggestions": suggestions,
                "objective_count": len(objectives),
                "endpoint_count": len(endpoints)
            }
        
        @self._agent_instance.tool
        async def suggest_endpoint_types(
            ctx: RunContext[SectionAgentDeps],
            indication: str = Field(description="Target disease or condition"),
            intervention_type: str = Field(description="Type of intervention being studied")
        ) -> Dict[str, Any]:
            """Suggest appropriate endpoint types based on indication and intervention"""
            # This would integrate with knowledge base for regulatory guidance
            return {
                "suggested_primary_endpoints": [
                    "Overall survival",
                    "Progression-free survival", 
                    "Objective response rate"
                ],
                "suggested_secondary_endpoints": [
                    "Safety and tolerability",
                    "Quality of life measures",
                    "Biomarker analysis"
                ],
                "regulatory_considerations": [
                    "FDA guidance on clinical trial endpoints",
                    "EMA recommendations for oncology trials"
                ]
            }

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> ObjectivesEndpointsSection:
        """Generate final objectives and endpoints section"""
        return ObjectivesEndpointsSection(
            primary_objective=gathered_info.primary_objective or "To evaluate the efficacy of the investigational treatment",
            primary_endpoint=gathered_info.primary_endpoint or "Overall response rate",
            secondary_objectives=gathered_info.secondary_objectives or [
                "To evaluate safety and tolerability",
                "To assess pharmacokinetics"
            ],
            secondary_endpoints=gathered_info.secondary_endpoints or [
                "Incidence of adverse events",
                "Pharmacokinetic parameters"
            ],
            exploratory_endpoints=gathered_info.exploratory_endpoints or [
                "Biomarker analysis",
                "Quality of life measures"
            ]
        )