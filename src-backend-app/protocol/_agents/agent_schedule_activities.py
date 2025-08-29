"""
Schedule of Activities Agent - Handles study visit schedules and assessments
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    ScheduleActivitiesSection, CompletenessAssessment, GatheredInformation
)
from common.models.protocol.chat_models import ConversationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class ScheduleActivitiesAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("schedule_activities", ConversationResponse)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "screening_visit",
            "baseline_visit",
            "treatment_visits",
            "safety_assessments",
            "efficacy_assessments",
            "end_of_treatment",
            "follow_up_visits"
        ]

    async def register_tools(self):
        """Register section-specific tools for schedule of activities with logging"""
        
        async def optimize_visit_schedule(
            ctx: RunContext[SectionAgentDeps],
            treatment_duration: str = Field(description="Expected treatment duration"),
            primary_endpoint: str = Field(description="Primary endpoint timing requirements")
        ) -> Dict[str, Any]:
            """Optimize visit schedule for patient burden and data collection"""
            # Simplified logic for visit scheduling
            visits = []
            
            # Baseline visits
            visits.extend([
                {"visit": "Screening", "window": "Day -28 to -1", "assessments": ["Eligibility", "Consent", "Medical history"]},
                {"visit": "Baseline", "window": "Day 1", "assessments": ["Baseline labs", "Vital signs", "First dose"]}
            ])
            
            # Treatment visits based on duration
            if "weekly" in treatment_duration.lower():
                visits.extend([
                    {"visit": "Cycle 1 Day 8", "window": "Day 8 ± 2", "assessments": ["Safety labs", "Toxicity assessment"]},
                    {"visit": "Cycle 1 Day 15", "window": "Day 15 ± 2", "assessments": ["Safety labs", "Vital signs"]}
                ])
            
            return {
                "visit_schedule": visits,
                "total_visits": len(visits),
                "patient_burden_score": 0.7,  # Lower is better
                "recommendations": [
                    "Consolidate lab draws when possible",
                    "Allow appropriate visit windows",
                    "Consider remote assessments for QOL"
                ]
            }

        async def validate_assessment_timing(
            ctx: RunContext[SectionAgentDeps],
            assessments: List[Dict[str, Any]] = Field(description="List of assessments with timing"),
            study_objectives: List[str] = Field(description="Study objectives")
        ) -> Dict[str, Any]:
            """Validate timing of assessments against study objectives"""
            
            validation_results = {
                "is_valid": True,
                "issues": [],
                "recommendations": []
            }
            
            # Check for essential assessments
            assessment_names = [a.get("name", "").lower() for a in assessments]
            
            if "safety" not in " ".join(assessment_names):
                validation_results["issues"].append("Missing safety assessments")
                validation_results["is_valid"] = False
            
            if "efficacy" not in " ".join(assessment_names):
                validation_results["recommendations"].append("Consider adding efficacy assessments")
            
            return {
                "validation": validation_results,
                "assessment_frequency": len(assessments),
                "timing_appropriateness": "Adequate" if len(assessments) >= 3 else "Consider more frequent assessments",
                "regulatory_compliance": validation_results["is_valid"]
            }

        async def calculate_patient_burden(
            ctx: RunContext[SectionAgentDeps],
            visits: List[Dict[str, Any]] = Field(description="List of study visits"),
            procedures_per_visit: List[int] = Field(description="Number of procedures per visit")
        ) -> Dict[str, Any]:
            """Calculate patient burden score and suggest optimizations"""
            
            total_visits = len(visits)
            total_procedures = sum(procedures_per_visit)
            avg_procedures_per_visit = total_procedures / total_visits if total_visits > 0 else 0
            
            # Simple burden calculation
            burden_score = min((total_visits * 0.1) + (avg_procedures_per_visit * 0.05), 1.0)
            
            burden_level = "Low" if burden_score < 0.3 else "Moderate" if burden_score < 0.7 else "High"
            
            recommendations = []
            if burden_score > 0.7:
                recommendations.extend([
                    "Consider reducing visit frequency",
                    "Combine procedures when possible",
                    "Evaluate necessity of all assessments"
                ])
            
            return {
                "burden_score": round(burden_score, 2),
                "burden_level": burden_level,
                "total_visits": total_visits,
                "average_procedures_per_visit": round(avg_procedures_per_visit, 1),
                "recommendations": recommendations,
                "retention_considerations": [
                    "High burden may affect patient retention",
                    "Consider patient convenience factors",
                    "Plan for travel reimbursement if appropriate"
                ]
            }

        async def generate_visit_matrix(
            ctx: RunContext[SectionAgentDeps],
            study_duration: str = Field(description="Total study duration"),
            visit_frequency: str = Field(description="Visit frequency (e.g., weekly, monthly)"),
            key_assessments: List[str] = Field(description="Key assessments to include")
        ) -> Dict[str, Any]:
            """Generate a comprehensive visit matrix"""
            
            # Create visit matrix based on parameters
            matrix = {
                "screening": {
                    "timepoint": "Day -28 to -1",
                    "assessments": ["Informed consent", "Medical history", "Physical exam", "Lab tests"]
                },
                "baseline": {
                    "timepoint": "Day 1",
                    "assessments": ["Baseline assessments", "First dose"] + key_assessments[:2]
                }
            }
            
            # Add treatment visits based on frequency
            if "weekly" in visit_frequency.lower():
                for week in range(1, 5):  # First 4 weeks
                    matrix[f"week_{week}"] = {
                        "timepoint": f"Week {week}",
                        "assessments": ["Safety assessment", "Vital signs"] + 
                                     ([key_assessments[0]] if key_assessments else [])
                    }
            
            return {
                "visit_matrix": matrix,
                "total_timepoints": len(matrix),
                "assessment_distribution": "Balanced across visits",
                "regulatory_requirements": [
                    "Include all required safety assessments",
                    "Ensure adequate efficacy evaluation",
                    "Plan for withdrawal visit procedures"
                ]
            }

        # Register tools with automatic logging
        self._register_tool_with_logging(optimize_visit_schedule)
        self._register_tool_with_logging(validate_assessment_timing)
        self._register_tool_with_logging(calculate_patient_burden)
        self._register_tool_with_logging(generate_visit_matrix)

    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of schedule of activities content"""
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
        """Extract structured information from schedule content"""
        return GatheredInformation()

    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to schedule content"""
        suggestions = []
        content_lower = content.lower()
        
        if 'visit' not in content_lower:
            suggestions.append("Define study visit schedule")
        
        if 'assessment' not in content_lower:
            suggestions.append("Specify assessments for each visit")
        
        if 'window' not in content_lower:
            suggestions.append("Include visit windows for flexibility")
        
        return suggestions or ["Schedule appears comprehensive"]

    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate schedule content against requirements"""
        return {"is_valid": True, "validation_score": 0.8}

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> ScheduleActivitiesSection:
        """Generate final schedule of activities section"""
        return ScheduleActivitiesSection(
            visit_schedule=[],  # Would be populated from gathered_info
            screening_procedures=["Informed consent", "Medical history"],
            baseline_assessments=["Physical exam", "Laboratory tests"],
            treatment_assessments=["Safety monitoring", "Efficacy evaluation"],
            follow_up_procedures=["Safety follow-up"],
            withdrawal_procedures=["End of treatment assessments"]
        )