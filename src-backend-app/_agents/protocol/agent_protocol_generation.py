"""
Protocol Generation Agent - Handles complete protocol document generation
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import RunContext
from pydantic import Field
import os
import logging

from common.models.my_trials.chat_models import ProtocolGenerationResponse
from _agents._base import SectionAgentDeps, BaseSectionAgent

logger = logging.getLogger(__name__)


class ProtocolGenerationAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("generate_protocol", ProtocolGenerationResponse)  # Returns complete protocol documents

    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "full_protocol_objectives_endpoints", "full_protocol_study_design", 
            "full_protocol_eligibility_criteria", "full_protocol_study_intervention", 
            "full_protocol_statistical_considerations", "full_protocol_schedule_activities"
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
    
    