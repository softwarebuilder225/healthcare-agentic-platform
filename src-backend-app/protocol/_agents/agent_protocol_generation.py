"""
Protocol Generation Agent - Handles complete protocol document generation
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import RunContext
from pydantic import Field
import os
import logging

from common.models.protocol.section_models import CompletenessAssessment, GatheredInformation
from common.models.protocol.chat_models import ProtocolGenerationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent

logger = logging.getLogger(__name__)


class ProtocolGenerationAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("generate_protocol", ProtocolGenerationResponse)  # Returns complete protocol documents

    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "objectives_endpoints", "study_design", 
            "eligibility_criteria", "study_intervention", 
            "statistical_considerations", "schedule_activities"
        ]
    
    async def register_tools(self):
        """Register section-specific tools for protocol generation with logging"""
        
        async def validate_final_protocol(
            ctx: RunContext[SectionAgentDeps],
            protocol_document: str = Field(description="Complete protocol document content"),
            required_sections: List[str] = Field(description="List of required section names", default=[])
        ) -> Dict[str, Any]:
            """Validate the final generated protocol document"""
            
            validation_results = {
                "is_valid": True,
                "validation_score": 0.0,
                "document_stats": {},
                "completeness_check": {},
                "formatting_check": {},
                "content_quality": {},
                "issues": [],
                "warnings": [],
                "recommendations": []
            }
            
            # Document statistics
            word_count = len(protocol_document.split())
            line_count = len(protocol_document.split('\n'))
            char_count = len(protocol_document)
            
            validation_results["document_stats"] = {
                "word_count": word_count,
                "line_count": line_count,
                "character_count": char_count,
                "estimated_pages": word_count // 250  # Rough estimate
            }
            
            # Completeness check
            required_elements = required_sections or self._get_required_elements()
            found_elements = []
            missing_elements = []
            
            document_lower = protocol_document.lower()
            for element in required_elements:
                element_check = element.replace("_", " ")
                if element_check in document_lower:
                    found_elements.append(element)
                else:
                    missing_elements.append(element)
            
            completeness_score = len(found_elements) / len(required_elements) if required_elements else 1.0
            validation_results["completeness_check"] = {
                "score": completeness_score,
                "found_elements": found_elements,
                "missing_elements": missing_elements
            }
            
            # Formatting check
            has_headers = '#' in protocol_document
            has_tables = '|' in protocol_document
            has_lists = any(marker in protocol_document for marker in ['- ', '* ', '1. '])
            
            validation_results["formatting_check"] = {
                "has_markdown_headers": has_headers,
                "has_tables": has_tables,
                "has_lists": has_lists,
                "formatting_score": sum([has_headers, has_tables, has_lists]) / 3
            }
            
            # Content quality assessment
            if word_count < 1000:
                validation_results["issues"].append("Document appears too short for a complete protocol")
                validation_results["is_valid"] = False
            elif word_count < 5000:
                validation_results["warnings"].append("Document may be missing detailed sections")
            
            if completeness_score < 0.8:
                validation_results["issues"].append(f"Missing required sections: {', '.join(missing_elements)}")
                validation_results["is_valid"] = False
            
            # Calculate overall validation score
            content_score = min(word_count / 10000, 1.0)  # Normalize to 10k words
            overall_score = (completeness_score + validation_results["formatting_check"]["formatting_score"] + content_score) / 3
            validation_results["validation_score"] = overall_score
            
            # Recommendations
            if word_count > 50000:
                validation_results["recommendations"].append("Consider breaking into multiple documents")
            if not has_headers:
                validation_results["recommendations"].append("Add proper section headers for better organization")
            if missing_elements:
                validation_results["recommendations"].append("Add missing required sections before finalization")
            
            return validation_results

        # Register tools with automatic logging
        # self._register_tool_with_logging(validate_final_protocol)

    
    # async def assess_completeness(self, content: str) -> CompletenessAssessment:
    #     return CompletenessAssessment()
    
    # async def extract_information(self, content: str) -> GatheredInformation:
    #     return GatheredInformation()
    
    # async def suggest_improvements(self, content: str) -> List[str]:
    #     return []
    
    # async def validate_content(self, content: str) -> Dict[str, Any]:
    #     return {}



    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of generated protocol document"""
        required_elements = self._get_required_elements()
        missing_elements = []
        present_elements = []
        
        content_lower = content.lower()
        for element in required_elements:
            element_check = element.replace("_", " ")
            if element_check in content_lower:
                present_elements.append(element)
            else:
                missing_elements.append(element)
        
        completeness_score = len(present_elements) / len(required_elements)
        
        return CompletenessAssessment(
            is_complete=completeness_score >= 0.9,  # Higher threshold for complete protocols
            completeness_score=completeness_score,
            missing_elements=missing_elements,
            suggestions=[
                f"Add {element.replace('_', ' ')} section" for element in missing_elements
            ] if missing_elements else ["Protocol appears complete"]
        )

    async def extract_information(self, content: str) -> GatheredInformation:
        """Extract structured information from protocol document"""
        # Extract key protocol information
        extracted_data = {
            "document_type": "clinical_protocol",
            "word_count": len(content.split()),
            "has_tables": '|' in content,
            "has_references": 'reference' in content.lower() or 'citation' in content.lower(),
            "sections_detected": len([line for line in content.split('\n') if line.startswith('#')])
        }
        
        return GatheredInformation(
            extracted_data=extracted_data,
            confidence_score=0.9,
            sources=["protocol_document_analysis"],
            key_insights=[
                f"Protocol document with {extracted_data['word_count']} words",
                f"Contains {extracted_data['sections_detected']} main sections",
                "Ready for regulatory review" if extracted_data['word_count'] > 5000 else "May need additional content"
            ]
        )

    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to protocol document"""
        suggestions = []
        content_lower = content.lower()
        word_count = len(content.split())
        
        if word_count < 5000:
            suggestions.append("Expand sections to meet typical protocol length requirements")
        
        if 'objective' not in content_lower:
            suggestions.append("Ensure clear study objectives are included")
        
        if 'endpoint' not in content_lower:
            suggestions.append("Define primary and secondary endpoints")

        if 'study design' not in content_lower:
            suggestions.append("Clarify study design details")

        if 'eligibility criteria' not in content_lower:
            suggestions.append("Clarify eligibility criteria")

        if 'study intervention' not in content_lower:
            suggestions.append("Include study intervention details")

        if 'schedule activities' not in content_lower:
            suggestions.append("Add schedule of activities")

        if 'statistical considerations' not in content_lower:
            suggestions.append("Add statistical analysis plan")
        
        if 'safety' not in content_lower:
            suggestions.append("Include safety monitoring procedures")
        
        if '|' not in content:
            suggestions.append("Add tables for schedules and assessments")
        
        if 'ich' not in content_lower and 'gcp' not in content_lower:
            suggestions.append("Include regulatory compliance statements")
        
        if not suggestions:
            suggestions.append("Protocol document appears comprehensive and well-structured")
        
        return suggestions

    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate protocol document content"""

        print("Validating content script called")
        validation_results = {
            "is_valid": True,
            "issues": [],
            "warnings": [],
            "score": 0.0
        }
        
        word_count = len(content.split())
        
        if word_count < 1000:
            validation_results["issues"].append("Protocol document too short")
            validation_results["is_valid"] = False
        elif word_count < 3000:
            validation_results["warnings"].append("Protocol may be missing required sections")
        
        if 'objective' not in content.lower():
            validation_results["issues"].append("Missing study objectives")
            validation_results["is_valid"] = False
        
        if 'endpoint' not in content.lower():
            validation_results["issues"].append("Missing study endpoints")
            validation_results["is_valid"] = False

        if 'study design' not in content.lower():
            validation_results["issues"].append("Missing study design")
            validation_results["is_valid"] = False

        if 'eligibility criteria' not in content.lower():
            validation_results["issues"].append("Missing eligibility criteria")
            validation_results["is_valid"] = False

        if 'study intervention' not in content.lower():
            validation_results["issues"].append("Missing study intervention")
            validation_results["is_valid"] = False

        if 'schedule activities' not in content.lower():
            validation_results["issues"].append("Missing schedule activities")
            validation_results["is_valid"] = False

        if 'statistical considerations' not in content.lower():
            validation_results["issues"].append("Missing statistical considerations")
            validation_results["is_valid"] = False

        # Calculate score
        score = 1.0
        score -= len(validation_results["issues"]) * 0.3
        score -= len(validation_results["warnings"]) * 0.1
        
        # Bonus for comprehensive content
        if word_count > 10000:
            score += 0.1
        if '|' in content:  # Has tables
            score += 0.05
        
        validation_results["score"] = max(0.0, min(1.0, score))
        
        return validation_results
    
    