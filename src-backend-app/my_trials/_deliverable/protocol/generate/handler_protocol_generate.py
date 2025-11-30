import os
import logging
import boto3
import mimetypes
from typing import Optional, List, Dict, Any
from urllib import response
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
from common.models.protocol.chat_models                 import ProtocolGenerationResponse

from my_trials._deliverable.protocol.generate.helper_functions                 import format_document_output
from my_trials._deliverable.protocol.generate.make_prompt                      import make_input_prompt
from my_trials._deliverable.protocol.generate.prompts.main_system_prompt       import system_prompt

from common.utils.config_settings                       import get_settings
from common.ai.ai_settings                              import get_ai_settings
from common.ai.run_openai                               import invoke_openai_model


logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

# Get application settings
settings = get_settings()

# Get AI settings
ai_settings_instance = get_ai_settings()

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
    s3_key: Optional[str]  # Added S3 key field
    sections_included: List[Dict[str, Any]]
    total_sections: int
    approved_sections: int


def upload_to_s3(file_bytes: bytes, filename: str, protocol_info: ProtocolInfo, s3_prefix: str = "protocol-documents/") -> tuple[Optional[str], Optional[str]]:
    """
    Upload document to S3 bucket
    
    Args:
        file_bytes: Document bytes to upload
        filename: Name of the file
        protocol_info: Protocol information for metadata
        s3_prefix: S3 key prefix (folder structure)
    
    Returns:
        Tuple of (s3_key, s3_url) or (None, None) if upload failed
    """
    try:
        # validate environment variables for s3 upload
        if not all([settings.PROJECT_NAME, settings.STAGE, settings.ENV_REGION]):
            logger.error("Missing environment variables for S3 upload")
            return None, None
        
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
                    'uploaded_by': 'protocol_generator'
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
            protocol_uq_id=f"DEL-{deliverable.id}",  # Generate a unique ID for deliverable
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

async def handler(form: GenerateProtocolDocumentForm, db: DBSession) -> StandardResponse:
    """Main handler for generating protocol document"""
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
        
        logger.info("Approved Section contents retrieval completed")

        # Make input request prompt for the agent
        input_prompt = await make_input_prompt(
            protocol_info,
            section_contents
        )

        logger.info("Input prompt created")

        # Invoke the OpenAI model to generate protocol content
        OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
    
        if not OPENAI_API_KEY:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="OpenAI API key not configured",
                data=None
            )

        logger.info("Invoking LLM model for protocol content generation")
        output_text = invoke_openai_model(ai_settings_instance.OPENAI_MODEL_NAME, OPENAI_API_KEY, system_prompt, input_prompt)

        if not output_text:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Failed to generate protocol content from OpenAI",
                data=None
            )

        logger.info("Protocol content generation completed")

        # Convert generated content to desired format (markdown or docx)
        try:
            doc_bytes, content_type = format_document_output(output_text, form.output_format)
        except Exception as e:
            logger.error(f"Error formatting document: {e}")
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Error formatting document: {str(e)}",
                data=None
            )

        # Generate filename
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{protocol_info.trial_id}_clinical_protocol_{timestamp}.{form.output_format}"

        # Upload the document to S3 bucket
        s3_prefix = f"protocol-documents/{protocol_info.trial_id}/"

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
            message=f"Protocol document generated successfully and uploaded to S3",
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
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()
    
    # Test generate protocol document
    request = GenerateProtocolDocumentForm(
        user_id=1,
        org_id=1,
        deliverable_id=16,
        output_format="docx"
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Generate protocol document result:", result)