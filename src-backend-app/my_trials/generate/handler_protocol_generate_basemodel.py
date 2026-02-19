"""
Protocol Generation Handler using BaseModel Template Structure

This handler:
1. Retrieves section contexts from database
2. Maps DB sections to protocol template sections
3. Uses LLM to populate BaseModel sections with structured JSON
4. Converts BaseModel to DOCX using template_to_docx converter
"""

import os
import json
import logging
import asyncio
import traceback
from typing import Optional, List, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select, and_

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrialsDeliverables,
    MyTrialsDeliverablesTrialContext,
    MyTrialsInfo
)
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import SectionContentVersion
from common.sqlalchemy_models.my_trials._general.enum import ContentVersionStatus, SectionType
from common.utils.utils_litellm import LiteLLMClient
from common.utils.utils_documents import upload_document_to_s3
from common.sqlalchemy_models.user.org import Organization

from my_trials.generate.section_mapping import (
    get_template_section_class,
    DEFAULT_SECTIONS
)
from my_trials.generate.generate_protocol_template import (
    ClinicalTrialProtocol,
    Section_ObjectivesEndpoints,
    Section_StudyDesign,
    Section_EligibilityCriteria,
    Section_StudyIntervention,
    Section_ScheduleOfActivities,
    Section_StatisticalConsiderations,

)
from my_trials.generate.doc_section_filler import protocol_section_filler
# Create logger
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
# Suppress noisy third-party logs
logging.getLogger("LiteLLM").setLevel(logging.WARNING)

class GenerateProtocolDocumentForm(BaseModel):
    """Request model for generating final protocol document"""
    user_id                             : int = Field(..., description="User ID of the requester")
    org_id                              : int = Field(..., description="Organization ID")
    deliverable_id                         : int = Field(..., description="Protocol ID to generate document for")
    output_format                       : Optional[str] = Field("docx", description="Output format: markdown or docx")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "deliverable_id": 789,
                "output_format": "docx"
            }
        }
    }

class ProtocolInfo(BaseModel):
    """Model for protocol information data"""
    deliverable_id: int
    protocol_uq_id: str
    trial_id: str
    protocol_version_name: str
    status: str
    tags: List[str]
    notes: Optional[str]
    # Trial info
    trial_title: Optional[str]
    conditions: List[str]
    trial_info: Optional[str]
    organization_name: Optional[str]



class SectionContext(BaseModel):
    """Context for a single section from database"""
    section_id: int
    section_type: SectionType
    section_name: str
    section_number: int
    content: str
    version_number: float
    status: str
    
class GeneratedDocumentResponse(BaseModel):
    """Response model for generated document"""
    deliverable_id: int
    protocol_title: str
    filename: str
    s3_key: Optional[str]  # Added S3 key field
    sections_included: List[Dict[str, Any]]
    total_sections: int
    approved_sections: int


def upload_protocol_to_s3(file_bytes: bytes, filename: str, s3_prefix: str = "protocol-documents/") -> Optional[str]:
    """
    Upload protocol document to S3 bucket
    
    Args:
        file_bytes: Document bytes to upload
        filename: Name of the file
        s3_prefix: S3 key prefix (folder structure)
    
    Returns:
        S3 key if successful, None otherwise
    """
    try:
        logger.info(f"Uploading {filename} to S3")
        
        # Build full S3 key
        s3_key = f"{s3_prefix.rstrip('/')}/{filename}"
        print(f"S3 key for upload: {s3_key}")
        
        # Determine content type
        content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if filename.endswith(".docx"):
            content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif filename.endswith(".pdf"):
            content_type = "application/pdf"
        
        # Upload using utility function
        success = upload_document_to_s3(file_bytes, s3_key, content_type)
        
        if success:
            logger.info(f"Successfully uploaded {filename} to S3: {s3_key}")
            return s3_key
        else:
            logger.error(f"Failed to upload {filename} to S3")
            return None
        
    except Exception as e:
        logger.error(f"Error uploading protocol to S3: {str(e)}")
        return None



async def get_protocol_information(db: DBSession, deliverable_id: int, org_id: int) -> Optional[ProtocolInfo]:
    """Retrieve comprehensive protocol information including trial info"""
    try:
        # Query deliverable
        deliverable_query = select(MyTrialsDeliverables).where(
            and_(
                MyTrialsDeliverables.id == deliverable_id,
                MyTrialsDeliverables.org_id == org_id
            )
        )
        
        deliverable_result = await db.execute(deliverable_query)
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return None
        
        # Query trial contexts
        trial_context_query = select(MyTrialsDeliverablesTrialContext).where(
            MyTrialsDeliverablesTrialContext.deliverable_id == deliverable_id
        ).order_by(MyTrialsDeliverablesTrialContext.id)
        
        trial_context_result = await db.execute(trial_context_query)
        trial_contexts = trial_context_result.scalars().all()
        
        # Concatenate trial info
        concatenated_trial_info = None
        if trial_contexts:
            trial_info_parts = [tc.trial_info for tc in trial_contexts if tc.trial_info and tc.trial_info.strip()]
            if trial_info_parts:
                concatenated_trial_info = "\n\n".join(trial_info_parts)
        
        # Query trial info
        trial_info_query = select(MyTrialsInfo).where(
            MyTrialsInfo.my_trials_id == deliverable.my_trials_id
        )
        trial_info_result = await db.execute(trial_info_query)
        trial_info = trial_info_result.scalar_one_or_none()

        # Get organization name 
        query = select(Organization.name).where(Organization.id == org_id)
        org_result = await db.execute(query)
        org_name = org_result.scalars().first()

        
        protocol_info = ProtocolInfo(
            deliverable_id=deliverable.id,
            protocol_uq_id=f"SAMPLE-UQ-ID-{deliverable.id}",
            trial_id=str(deliverable.my_trials_id),
            protocol_version_name=deliverable.name,
            status=deliverable.status.value,
            tags=deliverable.tags or [],
            notes=deliverable.notes,
            trial_title=trial_info.trial_title if trial_info else None,
            conditions=trial_info.conditions or [] if trial_info else [],
            trial_info=concatenated_trial_info,
            organization_name=org_name
        )
        
        return protocol_info
    except Exception as e:
        logger.error(f"Error retrieving protocol information: {str(e)}")
        raise


async def get_section_contexts(db: DBSession, deliverable_id: int) -> List[SectionContext]:
    """Retrieve all approved section contents with their contexts"""
    try:
        acceptable_statuses = [ContentVersionStatus.APPROVED]
        
        query = select(
            SectionContentVersion.section_id,
            SectionContentVersion.content,
            SectionContentVersion.version_number,
            SectionContentVersion.status,
            SectionList.title,
            SectionList.section_type,
            SectionList.section_number
        ).join(
            SectionList, SectionContentVersion.section_id == SectionList.id
        ).where(
            and_(
                SectionList.deliverable_id == deliverable_id,
                SectionContentVersion.is_current == True,
                SectionContentVersion.status.in_(acceptable_statuses)
            )
        ).order_by(SectionList.section_number)
        
        result = await db.execute(query)
        rows = result.fetchall()
        
        section_contexts = []
        for row in rows:
            section_context = SectionContext(
                section_id=row.section_id,
                section_type=row.section_type,
                section_name=row.title,
                section_number=row.section_number,
                content=row.content,
                version_number=row.version_number,
                status=row.status.value
            )
            section_contexts.append(section_context)
        
        return section_contexts
    except Exception as e:
        logger.error(f"Error retrieving section contexts: {str(e)}")
        raise


def create_section_prompt(
    section_class: type,
    section_context: SectionContext,
    protocol_info: ProtocolInfo
) -> str:
    """
    Create prompt for LLM to populate a template section
    
    Args:
        section_class: BaseModel class for the section
        section_context: Relevant section context from DB
        protocol_info: Protocol metadata
        
    Returns:
        Formatted prompt string
    """
    # Get section info from context (section_number kept for logging/files only, NOT exposed to LLM)
    section_name = section_context.section_name if section_context else "Section"
    
    # Get JSON schema for the section
    schema = section_class.model_json_schema()
    schema_json = json.dumps(schema, indent=2)
    
    # Build context from DB sections
    context_text = ""
    if section_context:
        context_text += f"\n### {section_context.section_name}\n"
        context_text += f"{section_context.content}\n"
        context_text += "-" * 80 + "\n"
    
    prompt = f"""You are a medical writing expert creating a clinical trial protocol document.

## Protocol Metadata
- Protocol ID: {protocol_info.protocol_uq_id}
- Trial ID: {protocol_info.trial_id}
- Version: {protocol_info.protocol_version_name}
- Trial Title: {protocol_info.trial_title or 'Not specified'}
- Conditions: {', '.join(protocol_info.conditions) if protocol_info.conditions else 'Not specified'}

## Trial Context
{protocol_info.trial_info or 'No additional trial context provided'}

## Section to Generate
**{section_name}**

## Available Content from Database
{context_text}

## Task
You must populate the following Pydantic BaseModel structure with comprehensive, well-written clinical trial protocol content.

### BaseModel JSON Schema
```json
{schema_json}
```

## Instructions

### Numbering Rules (STRICTLY FOLLOW)
- Do NOT set any "number" field on subsections — these are assigned automatically by the system.
- The ONLY numbering you must set is `title_number` on `Para` objects that have a non-empty `title`.
- Use the format **x.S.P** where:
  - `x` is the literal character "x" (placeholder for the section number, resolved later)
  - `S` is the 1-based index of the subsection within this section (1, 2, 3, …)
  - `P` is the 1-based index of the titled paragraph within that subsection (1, 2, 3, …)
  - Example: first titled paragraph of the second subsection → `"x.2.1"`
- If a `Para` has no `title`, leave `title_number` as null.

### Content Rules
1. **Populate ALL subsections** defined in the schema with detailed, professional content.
   - Use the subsection titles to determine what each subsection should cover.
   - Create multiple `Para` objects per subsection for better organisation.

2. **Use the provided database content** as source material — extract, enhance, and professionalise it.

3. **Tables**: where structured data is appropriate, populate a `TableElement` with proper headers, rows, and a caption.

4. **Figures**: where a diagram or figure is appropriate, set `image_path` to a placeholder (e.g., `"figure_1.png"`) with a descriptive caption and `alt_text`.

5. **Paragraph formatting**:
   - `is_bulleted_list: true` for bullet-point paragraphs.
   - `is_numbered_list: true` for numbered-list paragraphs; set `list_index` to the item number (1, 2, 3, …).
   - Use `indent_level` for hierarchical/nested content.

6. **Be comprehensive** — this is a regulatory document requiring complete, precise, professional language.

## Output Format
Return a **single valid JSON object** matching the schema exactly. Rules:
- All required fields must be present.
- Do NOT include "number" on any subsection object.
- `title_number` must follow the `x.S.P` format described above, or be null.
- No explanations, no markdown fences, no preamble — raw JSON only.

Begin your JSON output now:
"""
    
    return prompt


async def generate_section_with_llm(
    section_class: type,
    section_context: SectionContext,
    protocol_info: ProtocolInfo,
    llm_client: LiteLLMClient,
    max_attempts: int = 3,
    approval_threshold: int = 80
) -> Optional[Any]:
    """
    Generate a single section using LLM with validation and retry
    
    Args:
        section_class: BaseModel class for section
        section_context: Relevant section context from DB
        protocol_info: Protocol metadata
        llm_client: LLM client instance
        max_attempts: Maximum generation attempts (default: 3)
        approval_threshold: Minimum validation score (default: 80)
        
    Returns:
        Populated BaseModel instance or None on error
    """
    from my_trials.generate.section_validator import validate_section_simple
    
    # Get section info from context
    section_number = section_context.section_number if section_context else 0
    section_name = section_context.section_name if section_context else "Unknown Section"
    
    logger.info(f"Generating '{section_name}' (DB Section {section_number})")
    
    feedback_history = []
    
    for attempt in range(1, max_attempts + 1):
        logger.info(f"Attempt {attempt}/{max_attempts}")
        
        try:
            # Create prompt (with feedback from previous attempt if exists)
            base_prompt = create_section_prompt(section_class, section_context, protocol_info)
            
            if feedback_history:
                # Add validation feedback to prompt
                feedback_section = "\n\n" + "="*60 + "\n"
                feedback_section += "PREVIOUS ATTEMPT HAD ISSUES - ADDRESS THESE:\n"
                feedback_section += "="*60 + "\n"
                for i, feedback in enumerate(feedback_history, 1):
                    feedback_section += f"\nAttempt {i} Feedback:\n{feedback}\n"
                feedback_section += "="*60 + "\n"
                
                prompt = base_prompt + feedback_section
            else:
                prompt = base_prompt
            
            # Call LLM
            response = await asyncio.to_thread(
                llm_client.generate_response,
                prompt=prompt,
                system_prompt="You are a medical writing AI that generates structured JSON for clinical trial protocols. Always return valid JSON that matches the provided schema exactly."
            )
            
            if not response or not response.strip():
                logger.warning(f"Empty response for '{section_name}'")
                if attempt >= max_attempts:
                    return section_class()
                continue
            
            # Parse JSON response
            try:
                # Clean response (remove markdown code blocks if present)
                cleaned_response = response.strip()
                if cleaned_response.startswith("```json"):
                    cleaned_response = cleaned_response[7:]
                if cleaned_response.startswith("```"):
                    cleaned_response = cleaned_response[3:]
                if cleaned_response.endswith("```"):
                    cleaned_response = cleaned_response[:-3]
                cleaned_response = cleaned_response.strip()
                
                # Parse JSON
                section_data = json.loads(cleaned_response)
                
                # Validate and create BaseModel instance
                section_instance = section_class(**section_data)
                
                logger.info(f"Successfully generated '{section_name}' (attempt {attempt})")
                
                # ==================== VALIDATION STEP ====================
                
                validation_result = await validate_section_simple(
                    section_instance=section_instance,
                    section_context=section_context,
                    llm_client=llm_client,
                    approval_threshold=approval_threshold
                )
                
                # Log validation results
                logger.info(f"Validation Score: {validation_result.score}/100")
                
                if validation_result.issues:
                    logger.info(f"Issues found: {', '.join(validation_result.issues)}")
                
                # Check if approved
                if validation_result.approved:
                    logger.info(f"✅ '{section_name}' APPROVED on attempt {attempt}")
                    return section_instance
                
                else:
                    # Not approved - add feedback for next attempt
                    logger.warning(f"❌ '{section_name}' NOT APPROVED (score: {validation_result.score})")
                    
                    if attempt < max_attempts:
                        feedback_history.append(validation_result.feedback)
                        logger.info(f"Retrying with feedback (attempt {attempt + 1}/{max_attempts})...")
                    else:
                        logger.warning(f"Max attempts ({max_attempts}) reached for '{section_name}'")
                        logger.warning(f"Final issues: {validation_result.issues}")
                        logger.warning(f"Suggestions: {validation_result.suggestions}")
                        
                        # Return best attempt even if not approved (with warning)
                        logger.warning(f"Returning '{section_name}' despite validation failure")
                        return section_instance
                
            except (json.JSONDecodeError, ValidationError) as e:
                logger.error(f"Error parsing JSON for '{section_name}' using class {section_class.__name__} (attempt {attempt}): {str(e)}")
                logger.debug(f"Raw response: {response[:500]}...")
                
                if attempt >= max_attempts:
                    return section_class()
                continue
            
        except Exception as e:
            logger.error(f"Error generating '{section_name}' (attempt {attempt}): {str(e)}")
            
            if attempt >= max_attempts:
                return section_class()
            continue
    
    # All attempts failed
    logger.error(f"Failed to generate '{section_name}' after {max_attempts} attempts")
    return section_class()


async def handler(form: GenerateProtocolDocumentForm, db: DBSession) -> StandardResponse:
    """Main handler for generating protocol document using BaseModel template"""
    try:
        # Get protocol information
        protocol_info = await get_protocol_information(db, form.deliverable_id, form.org_id)
        if not protocol_info:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        # Get section contexts
        section_contexts = await get_section_contexts(db, form.deliverable_id)
        if not section_contexts:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No approved section contents found for this protocol",
                data=None
            )
        
        logger.info(f"Retrieved {len(section_contexts)} section contexts")
        
        # Initialize LLM client
        ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
        if not ANTHROPIC_API_KEY:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Anthropic API key not configured",
                data=None
            )
        
        llm_client = LiteLLMClient(
            variable_name="ANTHROPIC_API_KEY",
            model_name="claude-sonnet-4-5",
            api_key=ANTHROPIC_API_KEY,
            # temperature=0.7,
            # max_tokens=8000,
            num_retries = 2
        )
        
        # Group contexts by template section
        section_context_map: Dict[any,any] ={}
        for ctx in section_contexts:
            mapping = get_template_section_class(ctx.section_type)
            if mapping:
                print(f"Mapping DB section '{ctx.section_name}' (type {ctx.section_type}) to template section class {mapping.__name__}")
                section_context_map[mapping] = ctx 
        
        # Generate all sections in parallel
        logger.info("Generating all sections with LLM...")
        
        section_tasks = []
        
        # Sections with DB content
        for section_class, context in section_context_map.items():
            
            if section_class:
                section_tasks.append(
                    generate_section_with_llm(
                        section_class, context, protocol_info, llm_client
                    )
                )
        
        # Execute all tasks in parallel
        generated_sections = await asyncio.gather(*section_tasks)
        
        # Build section dictionary
        sections_dict = {}
        for section_class, section_instance in zip(section_context_map.keys(), generated_sections):
            sections_dict[section_class] = section_instance
        
        # Fill in default sections (those without DB content)
        for section_num, section_class in DEFAULT_SECTIONS.items():
            if section_num not in sections_dict:
                sections_dict[section_num] = section_class()
        
        logger.info("All sections generated, assembling protocol...")
        
        # Create ClinicalTrialProtocol
        protocol = ClinicalTrialProtocol(
            protocol_number=protocol_info.protocol_uq_id,
            protocol_version=protocol_info.protocol_version_name,
            protocol_date=datetime.now().date(),
            study_title=protocol_info.trial_title or f"Protocol {protocol_info.protocol_uq_id}",
            sponsor=protocol_info.organization_name,
            section_objectives_endpoints=sections_dict.get( Section_ObjectivesEndpoints),
            section_study_design=sections_dict.get(Section_StudyDesign),
            section_eligibility_criteria=sections_dict.get( Section_EligibilityCriteria),
            section_study_intervention=sections_dict.get(Section_StudyIntervention),
            section_schedule_activities=sections_dict.get(Section_ScheduleOfActivities),
            section_statistical=sections_dict.get(Section_StatisticalConsiderations),
        )
        
        logger.info(f"Protocol assembled with {protocol.get_total_subsections()} subsections")
        

        # Upload to S3
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{protocol_info.trial_id}_protocol_{timestamp}.docx"
        s3_prefix = f"protocol-documents/{protocol_info.trial_id}/"
        # Convert to DOCX
        logger.info("Converting protocol to DOCX...")
        doc_bytes = protocol_section_filler(protocol,protocol_info.trial_id,s3_prefix)
        
        s3_key = upload_protocol_to_s3(doc_bytes, filename, s3_prefix)
        
        if not s3_key:
            logger.warning("Failed to upload document to S3, but continuing")
        
        # Prepare response
        sections_included = [
            {
                "section_id": ctx.section_id,
                "section_name": ctx.section_name,
                "section_number": ctx.section_number,
                "status": ctx.status,
                "version_number": ctx.version_number
            }
            for ctx in section_contexts
        ]
        
        response_data = GeneratedDocumentResponse(
            deliverable_id=form.deliverable_id,
            protocol_title=protocol_info.trial_title or f"Protocol {protocol_info.protocol_uq_id}",
            filename=filename,
            s3_key=s3_key,
            sections_included=sections_included,
            total_sections=len(sections_dict),
            approved_sections=len(section_contexts)
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Protocol document generated successfully with {protocol.get_total_subsections()} subsections",
            data=response_data.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error generating protocol document: {str(e)}")
        traceback.print_exc()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error generating protocol document: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'website'
    os.environ['PROJECT_NAME'] = 'kitsa'
    os.environ['ENV_REGION'] = 'us-east-1'
    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()
    
    # Test generate protocol document
    request = GenerateProtocolDocumentForm(
        user_id=61,
        org_id=1,
        deliverable_id=253,
        output_format="docx"
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Generate protocol document result:", result)
