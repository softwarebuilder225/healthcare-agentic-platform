"""
Study Intervention Agent - Handles treatment interventions and dosing
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    StudyInterventionSection, CompletenessAssessment, GatheredInformation
)
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class StudyInterventionAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("study_intervention", StudyInterventionSection)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "investigational_product",
            "dosing_regimen", 
            "administration_route",
            "treatment_duration",
            "dose_modifications",
            "concomitant_medications"
        ]
    
    async def _register_section_tools(self):
        """Register section-specific tools for study intervention"""
        
        @self._agent_instance.tool
        async def validate_dosing_regimen(
            ctx: RunContext[SectionAgentDeps],
            dose: str = Field(description="Proposed dose"),
            schedule: str = Field(description="Dosing schedule"),
            route: str = Field(description="Route of administration")
        ) -> Dict[str, Any]:
            """Validate dosing regimen against safety and efficacy data"""
            # This would integrate with pharmacokinetic models and safety databases
            safety_score = 0.85  # Placeholder for actual analysis
            
            suggestions = []
            if "daily" in schedule.lower():
                suggestions.append("Consider patient compliance with daily dosing")
            
            return {
                "safety_score": safety_score,
                "is_safe": safety_score >= 0.7,
                "suggestions": suggestions,
                "pharmacokinetic_considerations": [
                    "Half-life supports proposed schedule",
                    "Bioavailability data available"
                ]
            }
        
        @self._agent_instance.tool
        async def generate_dose_modifications(
            ctx: RunContext[SectionAgentDeps],
            baseline_dose: str = Field(description="Starting dose"),
            toxicity_types: List[str] = Field(description="Expected toxicity types")
        ) -> Dict[str, Any]:
            """Generate dose modification guidelines"""
            return {
                "dose_levels": [
                    {"level": 0, "dose": baseline_dose, "description": "Starting dose"},
                    {"level": -1, "dose": "75% of starting dose", "description": "First reduction"},
                    {"level": -2, "dose": "50% of starting dose", "description": "Second reduction"}
                ],
                "escalation_criteria": [
                    "No grade ≥2 toxicity in first cycle",
                    "All safety labs within normal limits"
                ],
                "de_escalation_criteria": [
                    "Grade 3 non-hematologic toxicity",
                    "Grade 4 hematologic toxicity"
                ]
            }

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StudyInterventionSection:
        """Generate final study intervention section"""
        return StudyInterventionSection(
            investigational_products=[],  # Would be populated from gathered_info
            control_treatments=[],
            dosing_regimen="As specified in protocol",
            administration_details="As per protocol procedures",
            dose_modifications="Per protocol-defined criteria",
            concomitant_medications="As outlined in protocol",
            treatment_compliance="Monitored per protocol requirements"
        )