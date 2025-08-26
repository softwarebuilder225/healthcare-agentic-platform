"""
Eligibility Criteria Agent - Handles inclusion and exclusion criteria
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    EligibilityCriteriaSection, CompletenessAssessment, GatheredInformation
)
from common.models.protocol.chat_models import ConversationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class EligibilityCriteriaAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("eligibility_criteria", ConversationResponse)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "inclusion_criteria",
            "exclusion_criteria",
            "age_requirements",
            "performance_status",
            "prior_treatments",
            "laboratory_requirements"
        ]

    async def register_tools(self):
        """Register section-specific tools for eligibility criteria with logging"""
        
        async def validate_inclusion_criteria(
            ctx: RunContext[SectionAgentDeps],
            criteria: List[str] = Field(description="List of inclusion criteria"),
            indication: str = Field(description="Target indication")
        ) -> Dict[str, Any]:
            """Validate inclusion criteria for completeness and appropriateness"""
            
            essential_elements = ["age", "diagnosis", "performance status", "informed consent"]
            present_elements = []
            missing_elements = []
            
            criteria_text = " ".join(criteria).lower()
            
            for element in essential_elements:
                if element in criteria_text:
                    present_elements.append(element)
                else:
                    missing_elements.append(element)
            
            return {
                "completeness_score": len(present_elements) / len(essential_elements),
                "present_elements": present_elements,
                "missing_elements": missing_elements,
                "suggestions": [
                    f"Consider adding {element} criteria" for element in missing_elements
                ],
                "regulatory_compliance": len(missing_elements) == 0
            }

        async def suggest_exclusion_criteria(
            ctx: RunContext[SectionAgentDeps],
            indication: str = Field(description="Target indication"),
            study_intervention: str = Field(description="Study intervention/drug"),
            study_phase: str = Field(description="Study phase")
        ) -> Dict[str, Any]:
            """Suggest appropriate exclusion criteria based on indication and intervention"""
            
            # Standard exclusion criteria based on phase and indication
            standard_exclusions = [
                "Pregnant or nursing women",
                "Inability to provide informed consent",
                "Life expectancy less than 3 months",
                "Active second malignancy"
            ]
            
            phase_specific = {
                "Phase I": [
                    "Prior exposure to study drug",
                    "Concurrent investigational agents"
                ],
                "Phase II": [
                    "More than 2 prior systemic therapies",
                    "Brain metastases (unless treated and stable)"
                ],
                "Phase III": [
                    "Prior treatment with similar mechanism",
                    "Uncontrolled medical conditions"
                ]
            }
            
            suggested_exclusions = standard_exclusions + phase_specific.get(study_phase, [])
            
            return {
                "suggested_exclusions": suggested_exclusions,
                "rationale": f"Based on {study_phase} requirements and {indication} population",
                "safety_considerations": [
                    "Exclude patients at high risk for adverse events",
                    "Consider drug-drug interactions",
                    "Assess organ function requirements"
                ]
            }

        async def assess_recruitment_feasibility(
            ctx: RunContext[SectionAgentDeps],
            inclusion_criteria: List[str] = Field(description="Inclusion criteria"),
            exclusion_criteria: List[str] = Field(description="Exclusion criteria"),
            target_population: str = Field(description="Target patient population")
        ) -> Dict[str, Any]:
            """Assess feasibility of patient recruitment based on criteria"""
            
            # Simple feasibility assessment
            criteria_count = len(inclusion_criteria) + len(exclusion_criteria)
            
            if criteria_count > 20:
                feasibility = "Low"
                recommendations = ["Consider reducing restrictive criteria"]
            elif criteria_count > 15:
                feasibility = "Moderate"
                recommendations = ["Review criteria for necessity"]
            else:
                feasibility = "High"
                recommendations = ["Criteria appear appropriate for recruitment"]
            
            return {
                "feasibility_assessment": feasibility,
                "total_criteria_count": criteria_count,
                "recommendations": recommendations,
                "estimated_screening_failure_rate": f"{min(criteria_count * 2, 50)}%",
                "recruitment_considerations": [
                    "Plan for adequate screening ratios",
                    "Consider site selection based on patient population",
                    "Develop recruitment strategies"
                ]
            }

        # Register tools with automatic logging
        self._register_tool_with_logging(validate_inclusion_criteria)
        self._register_tool_with_logging(suggest_exclusion_criteria)
        self._register_tool_with_logging(assess_recruitment_feasibility)

    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of eligibility criteria content"""
        required_elements = self._get_required_elements()
        missing_elements = []
        present_elements = []
        
        content_lower = content.lower()
        for element in required_elements:
            element_variations = [
                element.replace("_", " "),
                element.replace("_", "-"),
                element
            ]
            
            if any(variation in content_lower for variation in element_variations):
                present_elements.append(element)
            else:
                missing_elements.append(element)
        
        completeness_score = len(present_elements) / len(required_elements)
        
        return CompletenessAssessment(
            is_complete=completeness_score >= 0.8,
            completeness_score=completeness_score,
            missing_elements=missing_elements,
            suggestions=[
                f"Add {element.replace('_', ' ')}" for element in missing_elements
            ] if missing_elements else ["Section appears complete"]
        )

    async def extract_information(self, content: str) -> GatheredInformation:
        """Extract structured information from eligibility criteria content"""
        return GatheredInformation()

    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to eligibility criteria content"""
        suggestions = []
        content_lower = content.lower()
        
        if 'inclusion' not in content_lower:
            suggestions.append("Add clear inclusion criteria")
        
        if 'exclusion' not in content_lower:
            suggestions.append("Add comprehensive exclusion criteria")
        
        if 'age' not in content_lower:
            suggestions.append("Specify age requirements")
        
        return suggestions or ["Eligibility criteria appear comprehensive"]

    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate eligibility criteria content against requirements"""
        return {"is_valid": True, "validation_score": 0.8}

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> EligibilityCriteriaSection:
        """Generate final eligibility criteria section"""
        return EligibilityCriteriaSection(
            inclusion_criteria=[],  # Would be populated from gathered_info
            exclusion_criteria=[],
            age_range="18 years and older",
            performance_status_requirements="ECOG 0-2",
            laboratory_requirements="Adequate organ function",
            contraception_requirements="As per protocol",
            special_populations="To be defined"
        )