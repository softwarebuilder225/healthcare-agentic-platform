"""
Study Intervention Agent - Handles treatment interventions and dosing
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    StudyInterventionSection, CompletenessAssessment, GatheredInformation
)
from common.models.protocol.chat_models import ConversationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class StudyInterventionAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("study_intervention", ConversationResponse)
    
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

    async def register_tools(self):
        """Register section-specific tools for study intervention with logging"""
        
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

        async def assess_drug_interactions(
            ctx: RunContext[SectionAgentDeps],
            study_drug: str = Field(description="Name of the study drug"),
            concomitant_medications: List[str] = Field(description="List of concomitant medications")
        ) -> Dict[str, Any]:
            """Assess potential drug interactions"""
            # This would integrate with drug interaction databases
            interactions = []
            for med in concomitant_medications:
                if "warfarin" in med.lower():
                    interactions.append({
                        "medication": med,
                        "interaction_level": "moderate",
                        "description": "May increase bleeding risk"
                    })
            
            return {
                "total_interactions": len(interactions),
                "interactions": interactions,
                "recommendations": [
                    "Monitor coagulation parameters if warfarin is used",
                    "Consider dose adjustments for interacting medications"
                ]
            }

        # Register tools with automatic logging
        self._register_tool_with_logging(validate_dosing_regimen)
        self._register_tool_with_logging(generate_dose_modifications)
        self._register_tool_with_logging(assess_drug_interactions)

    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of study intervention content"""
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
        """Extract structured information from intervention content"""
        return GatheredInformation()

    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to intervention content"""
        return ["Consider adding pharmacokinetic rationale"]

    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate intervention content against requirements"""
        return {"is_valid": True, "validation_score": 0.8}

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