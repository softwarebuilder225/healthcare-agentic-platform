import logging
import boto3
import mimetypes
from markdownify import markdownify as md
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_
from datetime import datetime
from botocore.exceptions import ClientError, NoCredentialsError

from common.db.dependencies                             import DBSession
from common.models.api_models                           import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials        import MyTrialsDeliverables, MyTrialsDeliverablesTrialContext, MyTrialsInfo
from common.sqlalchemy_models.my_trials._general.sections         import SectionList
from common.sqlalchemy_models.my_trials._general.approval         import SectionContentVersion
from common.sqlalchemy_models.my_trials._general.enum             import ContentVersionStatus

from my_trials.generate.helper_functions                 import format_document_output

from common.utils.config_settings                       import get_settings

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

# Get application settings
settings = get_settings()


class GenerateProtocolDocumentDirectForm(BaseModel):
    """Request model for generating final protocol document without LLM processing"""
    user_id                             : int = Field(..., description="User ID of the requester")
    org_id                              : int = Field(..., description="Organization ID")
    deliverable_id                      : int = Field(..., description="Protocol ID to generate document for")
    output_format                       : Optional[str] = Field("docx", description="Output format: markdown or docx")
    include_metadata                    : Optional[bool] = Field(True, description="Include section metadata in document")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "deliverable_id": 789,
                "output_format": "docx",
                "include_metadata": True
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


class SectionContent(BaseModel):
    """Model for section content data"""
    section_id: int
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
    s3_key: Optional[str]
    sections_included: List[Dict[str, Any]]
    total_sections: int
    approved_sections: int


def upload_to_s3(file_bytes: bytes, filename: str, protocol_info: ProtocolInfo, s3_prefix: str = "protocol-documents/") -> Optional[str]:
    """
    Upload document to S3 bucket
    
    Args:
        file_bytes: Document bytes to upload
        filename: Name of the file
        protocol_info: Protocol information for metadata
        s3_prefix: S3 key prefix (folder structure)
    
    Returns:
        S3 key or None if upload failed
    """
    try:
        # validate environment variables for s3 upload
        if not all([settings.PROJECT_NAME, settings.STAGE, settings.ENV_REGION]):
            logger.error("Missing environment variables for S3 upload")
            return None
        
        logger.info("Starting S3 upload process")
        # Initialize S3 client
        s3_client = boto3.client('s3')

        # Get s3 Bucket Name for uploading protocol document generated
        ssm = boto3.client('ssm', region_name=settings.ENV_REGION)
        bucket_name = ssm.get_parameter(Name=f'/{settings.PROJECT_NAME}/{settings.STAGE}/s3/website/medialibrary/bucket_name').get('Parameter',{}).get('Value')

        # Create S3 key
        s3_key = f"{s3_prefix.rstrip('/')}/{filename}"

        content_type, encoding = mimetypes.guess_type(filename)
        
        # Upload file to S3
        try:
            s3_client.put_object(
                Bucket=bucket_name,
                Key=s3_key,
                Body=file_bytes,
                ContentType=content_type,
                Metadata={
                    'deliverable_id': str(protocol_info.deliverable_id),
                    'protocol_uq_id': protocol_info.protocol_uq_id,
                    'trial_id': protocol_info.trial_id,
                    'trial_title': protocol_info.trial_title or "N/A",
                    'protocol_version': protocol_info.protocol_version_name,
                    'uploaded_by': 'protocol_generator_direct',
                    'generation_type': 'direct_no_llm'
                }
            )
            logger.info(f"Uploaded {filename} to S3 bucket {bucket_name} with key {s3_key}")
        except Exception as e:
            logger.error(f"S3 upload error: {str(e)}")
            return None

        logger.info(f"Successfully uploaded {filename} to S3: {s3_key}")
        return s3_key

    except NoCredentialsError:
        logger.error("AWS credentials not found")
        return None
    except ClientError as e:
        logger.error(f"S3 upload failed: {str(e)}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error during S3 upload: {str(e)}")
        return None


async def get_protocol_information(db: DBSession, deliverable_id: int, org_id: int) -> Optional[ProtocolInfo]:
    """Retrieve comprehensive protocol information including trial info from deliverable contexts"""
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
        
        # Query all trial contexts for this deliverable
        trial_context_query = select(MyTrialsDeliverablesTrialContext).where(
            MyTrialsDeliverablesTrialContext.deliverable_id == deliverable_id
        ).order_by(MyTrialsDeliverablesTrialContext.id)
        
        trial_context_result = await db.execute(trial_context_query)
        trial_contexts = trial_context_result.scalars().all()
        
        # Concatenate all trial_info fields with separators
        concatenated_trial_info = None
        if trial_contexts:
            trial_info_parts = [tc.trial_info for tc in trial_contexts if tc.trial_info and tc.trial_info.strip()]
            if trial_info_parts:
                concatenated_trial_info = "\n\n".join(trial_info_parts)
        
        # Query trial info from parent my_trials for trial_title and conditions
        trial_info_query = select(MyTrialsInfo).where(
            MyTrialsInfo.my_trials_id == deliverable.my_trials_id
        )
        trial_info_result = await db.execute(trial_info_query)
        trial_info = trial_info_result.scalar_one_or_none()
        
        # Build protocol info object
        protocol_info = ProtocolInfo(
            deliverable_id=deliverable.id,
            protocol_uq_id=f"DEL-{deliverable.id}",
            trial_id=str(deliverable.my_trials_id),
            protocol_version_name=deliverable.name,
            status=deliverable.status.value,
            tags=deliverable.tags or [],
            notes=deliverable.notes,
            # Trial info from parent my_trials
            trial_title=trial_info.trial_title if trial_info else None,
            conditions=trial_info.conditions or [] if trial_info else [],
            # Concatenated trial info from deliverable contexts
            trial_info=concatenated_trial_info,
        )
        
        return protocol_info
    except Exception as e:
        logger.error(f"Error retrieving protocol information: {str(e)}")
        raise


async def get_approved_section_contents(db: DBSession, deliverable_id: int) -> List[SectionContent]:
    """Retrieve all approved (or current) section contents for a protocol"""
    try:
        # Define acceptable statuses
        acceptable_statuses = [ContentVersionStatus.APPROVED]
        
        # Query to get current content versions for all sections of the protocol
        query = select(
            SectionContentVersion.section_id,
            SectionContentVersion.content,
            SectionContentVersion.version_number,
            SectionContentVersion.status,
            SectionList.section_type.label("section_name"),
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
        
        section_contents = []
        for row in rows:
            section_content = SectionContent(
                section_id=row.section_id,
                section_name=row.section_name,
                section_number=row.section_number,
                content=row.content,
                version_number=row.version_number,
                status=row.status.value
            )
            section_contents.append(section_content)
        
        return section_contents
        
    except Exception as e:
        logger.error(f"Error retrieving section contents: {str(e)}")
        raise


def convert_html_to_markdown(html_content: str) -> str:
    """
    Convert HTML content to well-formatted markdown using markdownify
    
    Args:
        html_content: HTML content to convert
        
    Returns:
        Markdown formatted content
    """
    try:
        # Convert HTML to markdown using markdownify
        markdown_content = md(
            html_content,
            heading_style="ATX",  # Use # style headers
            bullets="-",  # Use - for unordered lists
            strong_em_symbol="**",  # Use ** for bold
            strip=["script", "style"],  # Remove script and style tags
        )
        
        # Post-process the markdown
        # Remove excessive blank lines
        lines = markdown_content.split('\n')
        cleaned_lines = []
        blank_count = 0
        
        for line in lines:
            if line.strip():
                cleaned_lines.append(line)
                blank_count = 0
            else:
                blank_count += 1
                if blank_count <= 2:
                    cleaned_lines.append(line)
        
        markdown_content = '\n'.join(cleaned_lines)
        
        # Clean up excessive newlines
        while '\n\n\n' in markdown_content:
            markdown_content = markdown_content.replace('\n\n\n', '\n\n')
        
        return markdown_content.strip()
        
    except Exception as e:
        logger.warning(f"Error converting HTML to markdown: {str(e)}. Returning original content.")
        return html_content


def format_section_content(content: str) -> str:
    """
    Format and clean section content for professional presentation
    Converts HTML content to markdown
    
    Args:
        content: Raw section content in HTML format
        
    Returns:
        Formatted section content in markdown
    """
    if not content:
        return ""
    
    # Convert HTML to markdown
    logger.info("Converting HTML content to markdown")
    content = convert_html_to_markdown(content)
    
    # Remove excessive blank lines (more than 2 consecutive)
    lines = content.split('\n')
    formatted_lines = []
    blank_count = 0
    
    for line in lines:
        if line.strip():
            formatted_lines.append(line)
            blank_count = 0
        else:
            blank_count += 1
            if blank_count <= 2:
                formatted_lines.append(line)
    
    formatted_content = '\n'.join(formatted_lines)
    
    # Ensure proper spacing around headers
    formatted_content = formatted_content.replace('\n#', '\n\n#')
    formatted_content = formatted_content.replace('#\n', '#\n\n')
    
    # Clean up any triple or more newlines to double newlines
    while '\n\n\n' in formatted_content:
        formatted_content = formatted_content.replace('\n\n\n', '\n\n')
    
    return formatted_content.strip()


def create_document_header(protocol_info: ProtocolInfo) -> str:
    """
    Create a professional document header with protocol information
    
    Args:
        protocol_info: Protocol information object
        
    Returns:
        Formatted header string in markdown
    """
    protocol_title = protocol_info.trial_title or f"Clinical Trial Protocol {protocol_info.protocol_uq_id}"
    generation_date = datetime.now().strftime("%B %d, %Y")
    
    header = f"""# {protocol_title}

---

## Document Information

| Field | Value |
|-------|-------|
| **Protocol ID** | {protocol_info.protocol_uq_id} |
| **Trial ID** | {protocol_info.trial_id} |
| **Version** | {protocol_info.protocol_version_name} |
| **Status** | {protocol_info.status} |
| **Document Date** | {generation_date} |
"""
    
    # Add conditions if available
    if protocol_info.conditions:
        header += f"| **Conditions** | {', '.join(protocol_info.conditions)} |\n"
    
    # Add tags if available
    if protocol_info.tags:
        header += f"| **Tags** | {', '.join(protocol_info.tags)} |\n"
    
    if protocol_info.notes:
        header += f"\n### Notes\n\n{protocol_info.notes}\n"
    
    if protocol_info.trial_info:
        header += f"\n### Trial Context\n\n{protocol_info.trial_info}\n"
    
    header += "\n---\n\n"
    
    return header


def create_table_of_contents(sections: List[Dict[str, Any]]) -> str:
    """
    Create a table of contents for the document
    
    Args:
        sections: List of section dictionaries with metadata
        
    Returns:
        Formatted table of contents string
    """
    toc = "## Table of Contents\n\n"
    
    for section in sections:
        section_num = section['section_number']
        section_name = section['section_name']
        toc += f"{section_num}. {section_name}\n"
    
    toc += "\n---\n\n"
    
    return toc


def join_sections_into_document(
    protocol_info: ProtocolInfo,
    section_contents: List[SectionContent],
    include_metadata: bool = True
) -> str:
    """
    Join all section contents into a well-formatted, professional document
    
    Args:
        protocol_info: Protocol information
        section_contents: List of section content objects
        include_metadata: Whether to include section metadata
        
    Returns:
        Complete formatted document as markdown string
    """
    logger.info(f"Joining {len(section_contents)} sections into document")
    
    # Sort sections by section number
    sorted_sections = sorted(section_contents, key=lambda x: x.section_number)
    
    # Create document header
    document = create_document_header(protocol_info)
    
    # Prepare sections list for TOC
    sections_for_toc = [
        {
            'section_number': s.section_number,
            'section_name': s.section_name
        }
        for s in sorted_sections
    ]
    
    # Add table of contents
    document += create_table_of_contents(sections_for_toc)
    
    # Add each section
    for idx, section in enumerate(sorted_sections, 1):
        logger.info(f"Processing section {idx}/{len(sorted_sections)}: {section.section_name}")
        
        # Add spacing before each major section (except first)
        if idx > 1:
            document += "\n\n"
        
        # Section heading with consistent formatting (uppercase)
        section_header = f"## {section.section_number}. {section.section_name.upper()}\n\n"
        
        # Add metadata if requested
        if include_metadata:
            section_header += f"*Version: {section.version_number} | Status: {section.status}*\n\n"
        
        # Format and clean the content
        formatted_content = format_section_content(section.content)
        
        # Add section to document
        document += section_header
        document += formatted_content
        document += "\n\n---\n"
    
    # Add document footer
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    document += f"\n\n---\n\n*Document generated on {timestamp}*\n"
    document += f"*Total sections: {len(sorted_sections)}*\n"
    
    logger.info("Document assembly complete")
    
    return document


async def handler(form: GenerateProtocolDocumentDirectForm, db: DBSession) -> StandardResponse:
    """Main handler for generating protocol document directly without LLM processing"""
    try:
        # Get comprehensive protocol information
        protocol_info = await get_protocol_information(db, form.deliverable_id, form.org_id)

        if not protocol_info:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        # Get all approved section contents
        section_contents = await get_approved_section_contents(db, form.deliverable_id)

        if not section_contents:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No approved section contents found for this protocol",
                data=None
            )
        
        logger.info(f"Retrieved {len(section_contents)} approved section contents")
        
        # Join sections into a well-formatted document
        combined_document = join_sections_into_document(
            protocol_info=protocol_info,
            section_contents=section_contents,
            include_metadata=form.include_metadata
        )
        
        logger.info("Document assembly completed successfully")

        # Convert generated content to desired format (markdown or docx)
        try:
            doc_bytes, content_type = format_document_output(combined_document, form.output_format)
        except Exception as e:
            logger.error(f"Error formatting document: {e}")
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Error formatting document: {str(e)}",
                data=None
            )

        # Generate filename
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{protocol_info.trial_id}_protocol_direct_{timestamp}.{form.output_format}"

        # Upload the document to S3 bucket
        s3_prefix = f"protocol-documents/{protocol_info.trial_id}/direct/"

        s3_key = upload_to_s3(doc_bytes, filename, protocol_info, s3_prefix)
        
        if not s3_key:
            logger.warning("Failed to upload document to S3, but continuing with local file")

        protocol_title = protocol_info.trial_title or f"Protocol {protocol_info.protocol_uq_id}"

        # Count section statuses
        approved_count = sum(1 for s in section_contents if s.status == ContentVersionStatus.APPROVED.value)
        
        # Prepare response data
        sections_included = [
            {
                "section_id": section.section_id,
                "section_name": section.section_name,
                "section_number": section.section_number,
                "status": section.status,
                "version_number": section.version_number
            }
            for section in section_contents
        ]
        
        response_data = GeneratedDocumentResponse(
            deliverable_id=form.deliverable_id,
            protocol_title=protocol_title,
            filename=filename,
            s3_key=s3_key,
            sections_included=sections_included,
            total_sections=len(section_contents),
            approved_sections=approved_count
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Protocol document generated successfully (direct mode) and uploaded to S3",
            data=response_data.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error generating protocol document: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error generating protocol document: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    os.environ['PROJECT_NAME'] = 'kitsa'
    os.environ['ENV_REGION'] = 'us-east-1'
    from common.utils.utils_test import test_handler
    
    # Test generate protocol document (direct mode)
    request = GenerateProtocolDocumentDirectForm(
        user_id=61,
        org_id=1,
        deliverable_id=156,
        output_format="docx",
        include_metadata=True
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Generate protocol document (direct mode) result:", result)
