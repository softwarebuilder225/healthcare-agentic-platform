"""
Statistical Considerations Agent - Handles sample size, analysis plans, and statistics
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    StatisticalConsiderationsSection, CompletenessAssessment, GatheredInformation
)
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class StatisticalConsiderationsAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("statistical_considerations", StatisticalConsiderationsSection)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "sample_size_calculation",
            "statistical_analysis_plan",
            "primary_analysis_method",
            "interim_analysis_plan",
            "missing_data_handling",
            "multiple_comparisons"
        ]
    
    async def _register_section_tools(self):
        """Register section-specific tools for statistical considerations"""
        
        @self._agent_instance.tool
        async def calculate_sample_size(
            ctx: RunContext[SectionAgentDeps],
            effect_size: float = Field(description="Expected effect size"),
            alpha: float = Field(description="Type I error rate", default=0.05),
            power: float = Field(description="Statistical power", default=0.80)
        ) -> Dict[str, Any]:
            """Calculate sample size based on study parameters"""
            # Simplified sample size calculation (placeholder)
            import math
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
        
        @self._agent_instance.tool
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

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StatisticalConsiderationsSection:
        """Generate final statistical considerations section"""
        return StatisticalConsiderationsSection(
            sample_size_justification=f"Sample size of {gathered_info.sample_size or 'TBD'} provides adequate power",
            statistical_analysis_plan="Detailed SAP will be finalized before database lock",
            primary_analysis_method="Intent-to-treat analysis",
            significance_level=0.05,
            power=0.80,
            interim_analyses="One planned interim analysis",
            missing_data_approach="Multiple imputation methods"
        )