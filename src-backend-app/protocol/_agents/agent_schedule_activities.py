"""
Schedule of Activities Agent - Handles study visit schedule and assessments
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    ScheduleActivitiesSection, CompletenessAssessment, GatheredInformation
)
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class ScheduleActivitiesAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("schedule_activities", ScheduleActivitiesSection)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "screening_period",
            "treatment_visits",
            "follow_up_schedule",
            "safety_assessments",
            "efficacy_assessments",
            "visit_windows"
        ]
    
    async def _register_section_tools(self):
        """Register section-specific tools for schedule of activities"""
        
        @self._agent_instance.tool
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

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> ScheduleActivitiesSection:
        """Generate final schedule of activities section"""
        return ScheduleActivitiesSection(
            screening_procedures=["Informed consent", "Medical history", "Laboratory tests"],
            treatment_schedule="Per protocol-defined cycles",
            assessment_schedule="Regular safety and efficacy evaluations",
            follow_up_procedures="Long-term safety monitoring",
            visit_windows="±3 days for most visits"
        )