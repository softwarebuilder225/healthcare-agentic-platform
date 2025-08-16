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
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class StudyDesignAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("study_design", StudyDesignSection)
    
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
    
    async def _register_section_tools(self):
        """Register section-specific tools for study design"""
        
        @self._agent_instance.tool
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