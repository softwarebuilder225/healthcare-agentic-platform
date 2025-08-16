"""
Eligibility Criteria Agent - Handles inclusion and exclusion criteria
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    EligibilityCriteriaSection, CompletenessAssessment, GatheredInformation
)
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class EligibilityCriteriaAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("eligibility_criteria", EligibilityCriteriaSection)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "target_population",
            "inclusion_criteria",
            "exclusion_criteria",
            "age_requirements",
            "performance_status",
            "prior_therapies"
        ]
    
    async def _register_section_tools(self):
        """Register section-specific tools for eligibility criteria"""
        
        @self._agent_instance.tool
        async def validate_eligibility_criteria(
            ctx: RunContext[SectionAgentDeps],
            inclusion_criteria: List[str] = Field(description="List of inclusion criteria"),
            exclusion_criteria: List[str] = Field(description="List of exclusion criteria")
        ) -> Dict[str, Any]:
            """Validate eligibility criteria for balance between safety and recruitment"""
            # Calculate overlap and conflicts
            overlap_score = 0.8  # Placeholder for actual analysis
            
            suggestions = []
            if len(inclusion_criteria) < 3:
                suggestions.append("Consider adding more specific inclusion criteria")
            if len(exclusion_criteria) > 10:
                suggestions.append("Consider consolidating exclusion criteria to avoid over-restriction")
            
            return {
                "overlap_score": overlap_score,
                "is_balanced": overlap_score >= 0.7,
                "suggestions": suggestions,
                "inclusion_count": len(inclusion_criteria),
                "exclusion_count": len(exclusion_criteria)
            }
        
        @self._agent_instance.tool
        async def suggest_standard_criteria(
            ctx: RunContext[SectionAgentDeps],
            indication: str = Field(description="Target disease or condition"),
            intervention_type: str = Field(description="Type of intervention")
        ) -> Dict[str, Any]:
            """Suggest standard eligibility criteria based on indication and intervention"""
            # This would integrate with knowledge base for disease-specific criteria
            return {
                "suggested_inclusion": [
                    "Adults ≥18 years of age",
                    "Confirmed diagnosis of target condition",
                    "ECOG performance status 0-2"
                ],
                "suggested_exclusion": [
                    "Pregnant or nursing women",
                    "Severe organ dysfunction",
                    "Concurrent investigational therapy"
                ],
                "regulatory_considerations": [
                    "FDA guidance on inclusion/exclusion criteria",
                    "ICH E6 GCP guidelines"
                ]
            }

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> EligibilityCriteriaSection:
        """Generate final eligibility criteria section"""
        return EligibilityCriteriaSection(
            target_population=gathered_info.target_population or "Adult patients with specified condition",
            inclusion_criteria=gathered_info.inclusion_criteria or [
                "Age ≥ 18 years",
                "Confirmed diagnosis",
                "Adequate performance status"
            ],
            exclusion_criteria=gathered_info.exclusion_criteria or [
                "Pregnant or nursing women",
                "Uncontrolled medical conditions",
                "Prior experimental therapy"
            ],
            screening_procedures=["Medical history", "Physical examination", "Laboratory tests"],
            washout_periods="Per protocol requirements"
        )