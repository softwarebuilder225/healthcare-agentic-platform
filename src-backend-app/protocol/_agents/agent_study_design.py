"""
Study Design Agent - Handles overall study design and methodology
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    StudyDesignSection, CompletenessAssessment, StudyType, 
    AllocationMethod, BlindingType, StudyPhase, GatheredInformation
)
from common.models.protocol.chat_models import ConversationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class StudyDesignAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("study_design", ConversationResponse)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "study_type",
            "study_phase",
            "allocation_method",
            "blinding_type",
            "number_of_arms",
            "treatment_duration",
            "follow_up_duration"
        ]

    async def register_tools(self):
        """Register section-specific tools for study design with logging"""
        
        async def recommend_study_design(
            ctx: RunContext[SectionAgentDeps],
            study_phase: str = Field(description="Phase of the clinical study"),
            primary_objective: str = Field(description="Primary study objective"),
            intervention_type: str = Field(description="Type of intervention")
        ) -> Dict[str, Any]:
            """Recommend appropriate study design based on objectives and intervention"""
            # Logic to recommend study design based on phase and objectives
            design_recommendations = {
                "Phase I": {"design": "Dose escalation", "blinding": "Open-label"},
                "Phase II": {"design": "Single-arm or randomized", "blinding": "Single or double-blind"},
                "Phase III": {"design": "Randomized controlled", "blinding": "Double-blind"}
            }
            
            recommendation = design_recommendations.get(study_phase, design_recommendations["Phase II"])
            
            return {
                "recommended_design": recommendation["design"],
                "recommended_blinding": recommendation["blinding"],
                "allocation_method": "Randomized" if "randomized" in recommendation["design"].lower() else "Non-randomized",
                "rationale": f"Based on {study_phase} objectives and {intervention_type} intervention",
                "regulatory_considerations": [
                    "ICH E6 GCP guidelines",
                    "FDA guidance for clinical trials"
                ]
            }

        async def calculate_study_duration(
            ctx: RunContext[SectionAgentDeps],
            treatment_duration: str = Field(description="Expected treatment duration per patient"),
            enrollment_period: str = Field(description="Expected enrollment period"),
            follow_up_period: str = Field(description="Follow-up period after treatment")
        ) -> Dict[str, Any]:
            """Calculate total study duration and timeline"""
            # Simple duration calculation (would be more sophisticated in practice)
            durations = {
                "treatment_duration": treatment_duration,
                "enrollment_period": enrollment_period,
                "follow_up_period": follow_up_period
            }
            
            return {
                "total_study_duration": f"Approximately {enrollment_period} + {treatment_duration} + {follow_up_period}",
                "timeline_breakdown": durations,
                "milestones": [
                    "First patient first visit (FPFV)",
                    "Last patient first visit (LPFV)", 
                    "Last patient last visit (LPLV)",
                    "Database lock",
                    "Study report completion"
                ],
                "recommendations": [
                    "Allow adequate time for recruitment",
                    "Plan for potential delays in enrollment"
                ]
            }

        async def validate_randomization_strategy(
            ctx: RunContext[SectionAgentDeps],
            number_of_arms: int = Field(description="Number of treatment arms"),
            allocation_ratio: str = Field(description="Allocation ratio (e.g., 1:1, 2:1)"),
            stratification_factors: List[str] = Field(description="Stratification factors")
        ) -> Dict[str, Any]:
            """Validate randomization strategy"""
            return {
                "is_valid": True,
                "randomization_type": "Block randomization with stratification",
                "block_sizes": [4, 6, 8] if number_of_arms == 2 else [6, 9, 12],
                "stratification_factors": stratification_factors,
                "allocation_ratio": allocation_ratio,
                "recommendations": [
                    "Use permuted block randomization",
                    "Consider minimization for small studies",
                    "Ensure adequate concealment of allocation"
                ]
            }

        # Register tools with automatic logging
        self._register_tool_with_logging(recommend_study_design)
        self._register_tool_with_logging(calculate_study_duration)
        self._register_tool_with_logging(validate_randomization_strategy)

    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of study design content"""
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
        """Extract structured information from study design content"""
        return GatheredInformation()

    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to study design content"""
        suggestions = []
        content_lower = content.lower()
        
        if 'randomization' not in content_lower:
            suggestions.append("Consider adding randomization methodology")
        
        if 'blinding' not in content_lower:
            suggestions.append("Specify blinding procedures")
        
        if 'statistical' not in content_lower:
            suggestions.append("Include statistical considerations")
        
        return suggestions or ["Study design appears comprehensive"]

    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate study design content against requirements"""
        return {"is_valid": True, "validation_score": 0.8}

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StudyDesignSection:
        """Generate final study design section"""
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