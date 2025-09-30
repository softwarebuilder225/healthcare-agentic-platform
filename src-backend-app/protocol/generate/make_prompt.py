import logging
from typing import Optional, List, Dict, Any

from protocol.generate.prompts.one_shot_example_protocol    import one_shot_example_protocol_document

from common.sqlalchemy_models.protocol.enum                 import SectionType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

async def extract_required_sections(section_contents: List) -> Dict[str, str]:
    """
    Extract the 6 required sections from section contents
    
    Args:
        section_contents: List of SectionContent objects
        
    Returns:
        Dictionary mapping normalized section keys to content
    """
    
    found_sections = {}
    
    for section in section_contents:
        if not section.content.strip():
            logger.warning(f"Missing or empty content in section: {section.section_name}")
            found_sections[str(section.section_name)] = f"[{section.section_name} content missing]"
            continue

        found_sections[str(section.section_name)] = section.content.strip()

    return found_sections

async def make_input_prompt(protocol_info: Dict[str, Any], section_contents: List) -> str:
    """
    Create input prompt for OpenAI API to generate clinical trial protocol
    
    Args:
        protocol_info: ProtocolInfo object with trial details
        section_contents: List of SectionContent objects from database        
    Returns:
        Formatted prompt string for OpenAI API
        
    Raises:
        ValueError: If required sections are missing or protocol info is invalid
    """
    try: 
        logger.info(f"Creating input prompt for protocol {protocol_info.protocol_id}")
            
        # Validate inputs
        if not protocol_info:
            raise ValueError("Protocol information is required")
        
        if not section_contents:
            raise ValueError("No section contents provided")
        
        if not one_shot_example_protocol_document or not one_shot_example_protocol_document.strip():
            raise ValueError("Protocol one shot example is empty or missing")
        
        # Extract the required sections
        required_sections = await extract_required_sections(section_contents)

        if not required_sections:
            raise ValueError("No valid section contents found")
        
        # make user prompt
        user_prompt = f"""
## Protocol Details
- Protocol ID: {protocol_info.protocol_uq_id}
- Trial ID: {protocol_info.trial_id}
- Version: {protocol_info.protocol_version_name}
- Status: {protocol_info.status}
- Trial Title: {protocol_info.trial_title or 'Not specified'}
- Study Phase: {protocol_info.study_phase or 'Not specified'}
- Study Type: {protocol_info.study_type or 'Not specified'}
- Primary Indication: {protocol_info.primary_indication or 'Not specified'}
- Intervention Model: {protocol_info.intervention_model or 'Not specified'}
- Primary Purpose: {protocol_info.primary_purpose or 'Not specified'}
- Conditions: {', '.join(protocol_info.conditions) if protocol_info.conditions else 'Not specified'}\n
"""
        if protocol_info.background_scientific:
            user_prompt += f"- Background: {protocol_info.background_scientific}...\n"
        
        if protocol_info.trial_rationale:
            user_prompt += f"- Rationale: {protocol_info.trial_rationale}...\n"

        user_prompt += f"""

## Reference Protocol Example

{one_shot_example_protocol_document}

## New Protocol Section Content

### 1. OBJECTIVES AND ENDPOINTS
{required_sections.get(SectionType.OBJECTIVES_ENDPOINTS.value)}

### 2. STUDY DESIGN
{required_sections.get(SectionType.STUDY_DESIGN.value)}

### 3. ELIGIBILITY CRITERIA
{required_sections.get(SectionType.ELIGIBILITY_CRITERIA.value)}

### 4. STUDY INTERVENTION
{required_sections.get(SectionType.STUDY_INTERVENTION.value)}

### 5. SCHEDULE OF ACTIVITIES
{required_sections.get(SectionType.SCHEDULE_ACTIVITIES.value)}

### 6. STATISTICAL CONSIDERATIONS
{required_sections.get(SectionType.STATISTICAL_CONSIDERATIONS.value)}
"""

        logger.info(f"Input prompt created successfully")
        return user_prompt
    
    except Exception as e:
        logger.error(f"Error creating input prompt: {e}")
        raise
