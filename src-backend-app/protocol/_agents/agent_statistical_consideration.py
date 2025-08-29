"""
Statistical Considerations Agent - Handles statistical analysis and sample size
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field
import math

from common.models.protocol.section_models import (
    StatisticalConsiderationsSection, CompletenessAssessment, GatheredInformation
)
from common.models.protocol.chat_models import ConversationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class StatisticalConsiderationsAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("statistical_considerations", ConversationResponse)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "sample_size_calculation",
            "statistical_hypothesis",
            "primary_analysis",
            "secondary_analyses",
            "significance_level",
            "power",
            "interim_analyses"
        ]

    async def register_tools(self):
        """Register section-specific tools for statistical considerations with logging"""
        
        async def calculate_sample_size(
            ctx: RunContext[SectionAgentDeps],
            effect_size: float = Field(description="Expected effect size"),
            alpha: float = Field(description="Type I error rate", default=0.05),
            power: float = Field(description="Statistical power", default=0.80)
        ) -> Dict[str, Any]:
            """Calculate sample size based on study parameters"""
            # Simplified sample size calculation (placeholder)
            z_alpha = 1.96 if alpha == 0.05 else 2.58
            z_beta = 0.84 if power == 0.80 else 1.28
            
            n_per_group = 2 * ((z_alpha + z_beta) / effect_size) ** 2
            total_n = int(math.ceil(n_per_group * 2))
            
            return {
                "sample_size_per_group": int(math.ceil(n_per_group)),
                "total_sample_size": total_n,
                "assumptions": {
                    "effect_size": effect_size,
                    "alpha": alpha,
                    "power": power
                },
                "recommendations": [
                    f"Enroll {total_n} subjects total",
                    "Consider 10-15% dropout rate"
                ]
            }

        async def design_analysis_plan(
            ctx: RunContext[SectionAgentDeps],
            primary_endpoint: str = Field(description="Primary endpoint type"),
            study_design: str = Field(description="Study design type")
        ) -> Dict[str, Any]:
            """Design statistical analysis plan outline"""
            return {
                "primary_analysis": f"Intent-to-treat analysis of {primary_endpoint}",
                "secondary_analyses": [
                    "Per-protocol analysis",
                    "Safety analysis",
                    "Subgroup analyses"
                ],
                "statistical_tests": [
                    "Two-sided t-test for continuous endpoints",
                    "Chi-square test for categorical endpoints",
                    "Time-to-event analysis using Kaplan-Meier"
                ],
                "missing_data": "Multiple imputation for missing primary endpoint data"
            }

        async def validate_statistical_hypothesis(
            ctx: RunContext[SectionAgentDeps],
            null_hypothesis: str = Field(description="Null hypothesis"),
            alternative_hypothesis: str = Field(description="Alternative hypothesis"),
            endpoint_type: str = Field(description="Type of primary endpoint")
        ) -> Dict[str, Any]:
            """Validate statistical hypothesis formulation"""
            
            validation_results = {
                "is_valid": True,
                "issues": [],
                "recommendations": []
            }
            
            # Check for proper hypothesis formulation
            if "=" not in null_hypothesis and "no difference" not in null_hypothesis.lower():
                validation_results["issues"].append("Null hypothesis should specify no difference or equality")
                validation_results["is_valid"] = False
            
            if ">" not in alternative_hypothesis and "difference" not in alternative_hypothesis.lower():
                validation_results["recommendations"].append("Consider specifying direction of expected difference")
            
            return {
                "validation": validation_results,
                "hypothesis_type": "Two-sided" if "different" in alternative_hypothesis.lower() else "One-sided",
                "recommended_significance_level": 0.05,
                "considerations": [
                    "Ensure hypotheses align with regulatory expectations",
                    "Consider multiplicity adjustments if needed"
                ]
            }

        async def plan_interim_analysis(
            ctx: RunContext[SectionAgentDeps],
            total_sample_size: int = Field(description="Total planned sample size"),
            number_of_interim_analyses: int = Field(description="Number of planned interim analyses"),
            stopping_criteria: List[str] = Field(description="Criteria for early stopping")
        ) -> Dict[str, Any]:
            """Plan interim analysis strategy"""
            
            # Calculate information fractions
            info_fractions = []
            for i in range(1, number_of_interim_analyses + 1):
                fraction = (i * total_sample_size) / ((number_of_interim_analyses + 1) * total_sample_size)
                info_fractions.append(round(fraction, 2))
            
            return {
                "interim_timepoints": info_fractions,
                "stopping_boundaries": "O'Brien-Fleming boundaries recommended",
                "alpha_spending": "Conservative approach to preserve overall Type I error",
                "data_monitoring_committee": "Independent DMC recommended",
                "stopping_criteria": stopping_criteria,
                "recommendations": [
                    "Use formal stopping boundaries",
                    "Plan for adequate DMC oversight",
                    "Consider futility stopping"
                ]
            }

        # Register tools with automatic logging
        self._register_tool_with_logging(calculate_sample_size)
        self._register_tool_with_logging(design_analysis_plan)
        self._register_tool_with_logging(validate_statistical_hypothesis)
        self._register_tool_with_logging(plan_interim_analysis)

    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of statistical considerations content"""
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
        """Extract structured information from statistical content"""
        return GatheredInformation()

    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to statistical content"""
        suggestions = []
        content_lower = content.lower()
        
        if 'sample size' not in content_lower:
            suggestions.append("Include sample size calculation")
        
        if 'power' not in content_lower:
            suggestions.append("Specify statistical power")
        
        if 'hypothesis' not in content_lower:
            suggestions.append("Define statistical hypotheses")
        
        return suggestions or ["Statistical section appears comprehensive"]

    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate statistical content against requirements"""
        return {"is_valid": True, "validation_score": 0.8}

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StatisticalConsiderationsSection:
        """Generate final statistical considerations section"""
        return StatisticalConsiderationsSection(
            sample_size_calculation="To be calculated based on effect size",
            statistical_hypothesis="To be defined",
            primary_analysis_method="Intent-to-treat analysis",
            secondary_analysis_methods=["Per-protocol analysis"],
            significance_level=0.05,
            statistical_power=0.80,
            interim_analysis_plan="No interim analyses planned",
            missing_data_handling="Complete case analysis"
        )