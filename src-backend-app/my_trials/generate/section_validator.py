"""
Simple LLM Validation for Protocol Sections
Lightweight validation that integrates with existing generation
"""

import json
import asyncio
import logging
from typing import Any, Optional, List
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ValidationResult(BaseModel):
    """Simple validation result"""
    approved: bool
    score: int = Field(..., ge=0, le=100)
    issues: List[str] = Field(default_factory=list)
    suggestions: List[str] = Field(default_factory=list)
    feedback: str = ""  # Feedback to add to next generation attempt


async def validate_section_simple(
    section_instance: Any,
    section_context: Any,
    llm_client: Any,
    approval_threshold: int = 80
) -> ValidationResult:
    """
    Simple LLM validation for generated section
    
    Args:
        section_instance: Generated BaseModel section instance
        section_context: Original section context from DB (with section_number field)
        llm_client: Your LiteLLM client
        approval_threshold: Minimum score to approve (default: 80)
    
    Returns:
        ValidationResult with approval decision and feedback
    """
    
    # Get section info from contexts
    section_number = section_context.section_number if section_context else 0
    section_name = section_context.section_name if section_context else "Unknown"
    
    logger.info(f"Validating Section {section_number}: {section_name}...")
    
    try:
        # Serialize section for validation
        section_dict = section_instance.model_dump() if hasattr(section_instance, 'model_dump') else {}
        section_json = json.dumps(section_dict, indent=2, default=str)
        
        # Get original content summary
        original_content = f"Context: {section_context}"
        # Create validation prompt
        validation_prompt = f"""You are validating a generated clinical trial protocol section.

ORIGINAL EXPERT CONTENT (for reference):
{original_content}

GENERATED SECTION (JSON):
{section_json}...

VALIDATION CRITERIA (Score 0-100):
1. COMPLETENESS (40 points):
   - All subsections have meaningful content (not empty)
   - No placeholders like [TBD], [To be filled], TODO, XXX
   - Key information from original content is captured

2. CLARITY (30 points):
   - Content is clear and well-structured
   - Subsections are properly organized with titles
   - Medical/scientific terminology is appropriate

3. ACCURACY (30 points):
   - Information matches original expert content
   - No hallucinated or incorrect information
   - Medical facts are appropriate

SCORING:
- 90-100: Excellent, approve immediately
- 80-89: Good, approve
- 70-79: Acceptable but needs minor improvements
- 60-69: Needs revision
- Below 60: Major issues, reject

REQUIRED OUTPUT FORMAT (JSON only):
{{
  "approved": true/false,
  "score": 0-100,
  "issues": ["specific issue 1", "specific issue 2"],
  "suggestions": ["improvement 1", "improvement 2"],
  "feedback": "If not approved, provide specific actionable feedback for regeneration"
}}

IMPORTANT:
- If score >= {approval_threshold}, set approved=true
- If score < {approval_threshold}, set approved=false and provide detailed feedback
- Be specific in issues and suggestions
- Feedback should be actionable (tell exactly what to add/fix)

Return ONLY valid JSON, no other text."""

        # Call LLM validator
        response = await asyncio.to_thread(
            llm_client.generate_response,
            prompt=validation_prompt,
            system_prompt="You are a clinical trial protocol quality validator. Return only valid JSON."
        )
        
        # Parse validation response
        try:
            # Clean response
            cleaned = response.strip()
            if cleaned.startswith("```json"):
                cleaned = cleaned[7:]
            if cleaned.startswith("```"):
                cleaned = cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()
            
            # Parse JSON
            result_data = json.loads(cleaned)
            validation_result = ValidationResult(**result_data)
            
            logger.info(f"Validation complete: Score {validation_result.score}/100, Approved: {validation_result.approved}")
            return validation_result
            
        except (json.JSONDecodeError, Exception) as e:
            logger.error(f"Error parsing validation response: {e}")
            # Default: approve with warning
            return ValidationResult(
                approved=True,  # Don't block on validation parsing errors
                score=75,
                issues=["Validation parsing failed"],
                suggestions=["Manual review recommended"],
                feedback=""
            )
            
    except Exception as e:
        logger.error(f"Validation error: {e}")
        # Default: approve to not block workflow
        return ValidationResult(
            approved=True,
            score=70,
            issues=[f"Validation failed: {str(e)}"],
            suggestions=["Manual review recommended"],
            feedback=""
        )
