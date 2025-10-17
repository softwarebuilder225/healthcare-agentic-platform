"""
Objectives and Endpoints Agent - Handles study objectives and endpoint definitions
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    ObjectivesEndpointsSection, CompletenessAssessment, GatheredInformation
)
from common.models.protocol.chat_models import ConversationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class ObjectivesEndpointsAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("objectives_endpoints", ConversationResponse)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "primary_objective",
            "secondary_objectives", 
            "primary_endpoints",
            "secondary_endpoints",
            "exploratory_endpoints"
        ]

    async def register_tools(self):
        """Register section-specific tools for objectives and endpoints with logging"""
        
        async def validate_objective_endpoint_alignment(
            ctx: RunContext[SectionAgentDeps],
            objectives: List[str] = Field(description="List of study objectives"),
            endpoints: List[str] = Field(description="List of corresponding endpoints")
        ) -> Dict[str, Any]:
            """Validate objective-endpoint alignment and suggest improvements"""
            alignment_score = min(len(objectives), len(endpoints)) / max(len(objectives), len(endpoints), 1)
            
            suggestions = []
            if len(objectives) > len(endpoints):
                suggestions.append("Consider adding endpoints to measure all stated objectives")
            elif len(endpoints) > len(objectives):
                suggestions.append("Ensure all endpoints support specific study objectives")
            
            return {
                "alignment_score": alignment_score,
                "is_well_aligned": alignment_score >= 0.8,
                "suggestions": suggestions,
                "objective_count": len(objectives),
                "endpoint_count": len(endpoints)
            }
        async def get_knowledge_context(ctx: RunContext[SectionAgentDeps], query: str , max_results: int = 3) -> List:
            """   Searches the knowledge base for documents and information relevant to the query and returns 
                    ranked results based on similarity. Use this when you need evidence-based information to 
                    inform endpoint recommendations.
    
                Args:
                    query (str): Search query describing the topic, indication, endpoint type, or regulatory context needed.
                    max_results (int, optional): Maximum number of results to return. Defaults to 3.
                
                Returns:
                    List: Relevant context documents ranked by relevance. Empty list if no results found.
                
                When to Call:
                    - Need evidence or precedent for endpoint recommendations
                    - Questions about endpoint validation or feasibility for a specific indication
                    - Require regulatory or methodological context for endpoint design"""
            try:
                context = await ctx.deps.knowledge_base_service.get_knowledge_context(
                    query=query,
                    k=max_results,
                    min_similarity=20  # Minimum similarity threshold of 50%
                )
                return context
            except Exception as e:
                print(e)
                return []

        # async def suggest_endpoint_types(
        #     ctx: RunContext[SectionAgentDeps],
        #     indication: str = Field(description="Target disease or condition"),
        #     intervention_type: str = Field(description="Type of intervention being studied")
        # ) -> Dict[str, Any]:
        #     """Suggest appropriate endpoint types based on indication and intervention"""
        #     # This would integrate with knowledge base for regulatory guidance
        #     return {
        #         "suggested_primary_endpoints": [
        #             "Overall survival",
        #             "Progression-free survival", 
        #             "Objective response rate"
        #         ],
        #         "suggested_secondary_endpoints": [
        #             "Safety and tolerability",
        #             "Quality of life measures",
        #             "Biomarker analysis"
        #         ],
        #         "regulatory_considerations": [
        #             "FDA guidance on clinical trial endpoints",
        #             "EMA recommendations for oncology trials"
        #         ]
        #     }

        # Register tools with automatic logging
        self._register_tool_with_logging(validate_objective_endpoint_alignment)
        self._register_tool_with_logging(get_knowledge_context)
        # self._register_tool_with_logging(suggest_endpoint_types)

    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of objectives and endpoints content"""
        required_elements = self._get_required_elements()
        missing_elements = []
        present_elements = []
        
        # Check for presence of required elements in content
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
        """Extract structured information from objectives and endpoints content"""
        # This would use NLP to extract structured data
        # For now, return a structured representation
        
        extracted_data = {
            "objectives": {
                "primary": [],
                "secondary": [],
                "exploratory": []
            },
            "endpoints": {
                "primary": [],
                "secondary": [],
                "exploratory": []
            },
            "regulatory_considerations": []
        }
        
        # Simple keyword-based extraction (would be replaced with actual NLP)
        lines = content.split('\n')
        current_section = None
        
        for line in lines:
            line_lower = line.lower().strip()
            if 'primary objective' in line_lower:
                current_section = 'primary_objective'
            elif 'secondary objective' in line_lower:
                current_section = 'secondary_objective'
            elif 'primary endpoint' in line_lower:
                current_section = 'primary_endpoint'
            elif 'secondary endpoint' in line_lower:
                current_section = 'secondary_endpoint'
            elif line.strip() and current_section:
                # Extract content based on current section
                if 'objective' in current_section:
                    objective_type = current_section.replace('_objective', '')
                    extracted_data["objectives"][objective_type].append(line.strip())
                elif 'endpoint' in current_section:
                    endpoint_type = current_section.replace('_endpoint', '')
                    extracted_data["endpoints"][endpoint_type].append(line.strip())
        
        return GatheredInformation(
            extracted_data=extracted_data,
            confidence_score=0.7,
            sources=["manual_content_analysis"],
            key_insights=[
                f"Found {len(extracted_data['objectives']['primary'])} primary objectives",
                f"Found {len(extracted_data['endpoints']['primary'])} primary endpoints"
            ]
        )

    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to objectives and endpoints content"""
        suggestions = []
        content_lower = content.lower()
        
        # Check for common issues
        if 'primary objective' not in content_lower:
            suggestions.append("Clearly define the primary objective of the study")
        
        if 'primary endpoint' not in content_lower:
            suggestions.append("Specify the primary endpoint that will measure the primary objective")
        
        if 'secondary' not in content_lower:
            suggestions.append("Consider adding secondary objectives and endpoints")
        
        if len(content.split()) < 100:
            suggestions.append("Provide more detailed descriptions of objectives and endpoints")
        
        if 'measurable' not in content_lower and 'measure' not in content_lower:
            suggestions.append("Ensure all endpoints are clearly measurable and quantifiable")
        
        if 'timeline' not in content_lower and 'time' not in content_lower:
            suggestions.append("Include timeframes for endpoint assessments")
        
        if not suggestions:
            suggestions.append("Content appears well-structured. Consider regulatory guidance alignment.")
        
        return suggestions

    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate objectives and endpoints content against requirements"""
        validation_results = {
            "is_valid": True,
            "issues": [],
            "warnings": [],
            "score": 0.0
        }
        
        content_lower = content.lower()
        
        # Check for critical issues
        if 'primary objective' not in content_lower:
            validation_results["issues"].append("Missing primary objective")
            validation_results["is_valid"] = False
        
        if 'primary endpoint' not in content_lower:
            validation_results["issues"].append("Missing primary endpoint")
            validation_results["is_valid"] = False
        
        # Check for warnings
        if 'secondary' not in content_lower:
            validation_results["warnings"].append("No secondary objectives/endpoints specified")
        
        if len(content.split()) < 50:
            validation_results["warnings"].append("Content may be too brief")
        
        # Calculate score
        score = 1.0
        score -= len(validation_results["issues"]) * 0.3
        score -= len(validation_results["warnings"]) * 0.1
        validation_results["score"] = max(0.0, score)
        
        return validation_results

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> ObjectivesEndpointsSection:
        """Generate final objectives and endpoints section"""
        
        # Extract data from gathered information
        data = gathered_info.extracted_data if gathered_info.extracted_data else {}
        objectives = data.get("objectives", {})
        endpoints = data.get("endpoints", {})
        
        # Create section with extracted or default data
        section = ObjectivesEndpointsSection(
            primary_objective=objectives.get("primary", ["To be defined"])[0] if objectives.get("primary") else "To be defined",
            primary_endpoint=endpoints.get("primary", ["To be defined"])[0] if endpoints.get("primary") else "To be defined",
            secondary_objectives=objectives.get("secondary", []),
            secondary_endpoints=endpoints.get("secondary", []),
            exploratory_endpoints=endpoints.get("exploratory", []),
            statistical_considerations="Statistical analysis plan to be developed",
            regulatory_considerations=data.get("regulatory_considerations", [])
        )
        
        return section