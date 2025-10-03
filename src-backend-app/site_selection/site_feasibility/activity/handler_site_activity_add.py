import logging
import uuid
import hashlib
import boto3
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from fastapi import UploadFile
from botocore.exceptions import ClientError

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.site_selection.my_site_selection import (
    MySiteSelectionSites,
    SiteSelectionActivity,
    SiteSelectionActivityDocument
)
from common.sqlalchemy_models.site_selection.enum import ActivityType, PriorityType
from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation
from common.utils.config_settings import get_settings

from common.utils.utils_documents import (
    validate_document_file, upload_document_to_s3, 
    list_document_objects, delete_s3_objects, generate_random_key,
    get_site_activity_prefix
)


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# Get application settings
settings = get_settings()


# Define document upload info model
class DocumentUploadInfo(BaseModel):
    """Individual document information"""
    file: UploadFile
    description: Optional[str] = Field(None, description="Document description")


class AddSiteSelectionActivityForm(BaseModel):
    """Request model for adding an activity to a site selection site"""
    site_selection_site_id  : int = Field(..., description="Site Selection Site ID")

    user_id                 : Optional[int] = Field(None, description="ID of the user creating the activity")
    org_id                  : Optional[int] = Field(None, description="Organization ID")

    # Activity details
    activity_type           : str = Field(..., description="Type of activity")
    activity_detail         : Optional[str] = Field(None, description="Brief description of the activity")
    activity_info           : Optional[Dict[str, Any]] = Field(None, description="Additional structured information about the activity")

    # Priority and organization
    priority                : Optional[str] = Field("medium", description="Activity priority level")
    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    # documents to upload if any
    documents               : Optional[List[DocumentUploadInfo]] = Field(None, description="List of documents to upload")

    @field_validator('documents')
    @classmethod
    def validate_documents(cls, v, info):
        # If activity_type is document_upload, documents are required
        if info.data.get('activity_type') == ActivityType.DOCUMENT_UPLOAD.value:
            if not v or len(v) == 0:
                raise ValueError("At least one document is required when activity_type is 'document_upload'")
        
        # If documents are provided, validate them
        if v:
            # Check max documents (e.g., 10)
            if len(v) > 10:
                raise ValueError("Maximum of 10 documents allowed per activity")
            
            # Validate each document
            for idx, doc in enumerate(v):
                print(doc.file.filename)
                if not doc.file:
                    raise ValueError(f"Document at index {idx} is missing file")
                
                if not doc.file.filename:
                    raise ValueError(f"Document at index {idx} has no filename")
                
                # Validate file extension
                file_extension = '.' + doc.file.filename.split('.')[-1].lower() if '.' in doc.file.filename else ''
                
                if file_extension not in settings.DOCUMENT_ALLOWED_EXTENSIONS:
                    raise ValueError(
                        f"Document '{doc.file.filename}' has invalid file type '{file_extension}'. "
                        f"Allowed types: {', '.join(settings.DOCUMENT_ALLOWED_EXTENSIONS)}"
                    )
        
        return v

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_site_id": 789,
                "activity_type": "document_upload",
                "activity_detail": "Site qualification documents uploaded",
                "activity_info": {
                    "upload_reason": "Initial site assessment",
                    "reviewer": "Dr. Smith"
                },
                "priority": "high",
                "tags": ["qualification", "documents"],
                "notes": "Documents require review by medical team",
                "documents": [
                    {
                        "file": UploadFile(...),  # Placeholder for actual file upload
                        "description": "Site CV and facility information"
                    }
                ]
            }
        }
    }


class DocumentInfo(BaseModel):
    """Information about uploaded document"""
    document_id             : int
    document_type           : str
    file_name               : str
    file_path               : str
    file_size               : Optional[int] = None
    mime_type               : Optional[str] = None
    description             : Optional[str] = None


class AddedActivityResponse(BaseModel):
    """Response model for added activity"""
    id                      : int
    site_selection_site_id  : int
    activity_type           : str
    activity_detail         : Optional[str] = None
    activity_info           : Dict[str, Any] = {}
    priority                : str
    tags                    : List[str] = []
    notes                   : Optional[str] = None
    created_at              : str
    updated_at              : str

    # Document information (if activity_type is document_upload)
    uploaded_documents      : List[DocumentInfo] = []


async def handler(form: AddSiteSelectionActivityForm, db: DBSession):
    """Main handler for adding site selection activities"""
    try:
        # Verify the site selection site exists and get site details
        site_selection_site_query = select(
            MySiteSelectionSites,
            KitsaSite
        ).join(
            KitsaSite, MySiteSelectionSites.site_id == KitsaSite.id
        ).where(
            MySiteSelectionSites.id == form.site_selection_site_id
        )
        
        site_selection_result = await db.execute(site_selection_site_query)
        site_data = site_selection_result.first()
        
        if not site_data:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection site not found",
                data=None
            )

        site_selection_site, kitsa_site = site_data
        
        # Validate activity type
        try:
            activity_type_enum = ActivityType(form.activity_type)
        except ValueError:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid activity type: {form.activity_type}. Valid types: {[e.value for e in ActivityType]}",
                data=None
            )
        
        # Validate priority
        priority_enum = PriorityType.MEDIUM  # Default
        if form.priority:
            try:
                priority_enum = PriorityType(form.priority)
            except ValueError:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid priority: {form.priority}. Valid priorities: {[e.value for e in PriorityType]}",
                    data=None
                )
        
        print("validation done")
        print(settings.DOCUMENT_ALLOWED_EXTENSIONS)
        print(settings.DOCUMENT_MAX_FILE_SIZE)
        print(settings.MEDIALIBRARY_BUCKET)

        # Remove duplicate tags if provided
        unique_tags = list(set(form.tags)) if form.tags else []
        
        # Create new site selection activity
        new_activity = SiteSelectionActivity(
            site_selection_site_id=form.site_selection_site_id,
            activity_type=activity_type_enum,
            activity_detail=form.activity_detail,
            activity_info=form.activity_info or {},
            priority=priority_enum,
            tags=unique_tags,
            notes=form.notes
        )
        
        db.add(new_activity)
        await db.flush()  # Flush to get the ID
        
        print("activity created")
        # Handle document uploads if activity type is document_upload
        uploaded_documents = []
        if activity_type_enum == ActivityType.DOCUMENT_UPLOAD and form.documents:
            for document in form.documents:
                print(f"Processing document: {document.file.filename}")

                file = document.file
                description = document.description or f"Site document {file.filename}"

                # Validate file
                validate_document_file(file)
                
                # Read file data
                file_data = await file.read()
                file_size = len(file_data)

                # Generate unique filename base (temp variable, not stored in metadata)
                upload_key = generate_random_key()

                try:
                    # upload the file to s3 and add an entry in the documents table
                    s3_prefix = get_site_activity_prefix(
                        site_selection=site_selection_site.site_selection_id,
                        site_id=site_selection_site.site_id,
                        activity_id=new_activity.id
                    )
                    s3_key = f"{s3_prefix}{upload_key}_{file.filename}"

                    # Upload to S3
                    upload_success = upload_document_to_s3(
                        file_data=file_data,
                        key=s3_key,
                        content_type=file.content_type or "application/octet-stream"
                    )

                    if not upload_success:
                        raise Exception("Failed to upload document to storage")
                    
                    # Create document record
                    new_document = SiteSelectionActivityDocument(
                        activity_id=new_activity.id,
                        document_type="site_document",
                        file_name=file.filename,
                        file_path=s3_key,
                        file_size=file_size,
                        mime_type=file.content_type or "application/octet-stream",
                        description=description
                    )
                    db.add(new_document)
                    await db.flush()  # Flush to get the ID

                    # Add to response list
                    uploaded_documents.append(DocumentInfo(
                        document_id=new_document.id,
                        document_type=new_document.document_type,
                        file_name=new_document.file_name,
                        file_path=new_document.file_path,
                        file_size=new_document.file_size,
                        mime_type=new_document.mime_type,
                        description=new_document.description
                    ))


                    
                    logger.info(f"Successfully uploaded document {file.filename} for activity {new_activity.id}")
                    
                except Exception as e:
                    logger.error(f"Error processing file {file.filename}: {str(e)}")
                    await db.rollback()
                    return StandardResponse(
                        status=ResponseStatus.ERROR,
                        message=f"Error uploading document {file.filename}: {str(e)}",
                        data=None
                    )
        
        # Commit all changes
        await db.commit()
        
        # Prepare response
        response = AddedActivityResponse(
            id=new_activity.id,
            site_selection_site_id=new_activity.site_selection_site_id,
            activity_type=new_activity.activity_type.value,
            activity_detail=new_activity.activity_detail,
            activity_info=new_activity.activity_info or {},
            priority=new_activity.priority.value,
            tags=new_activity.tags or [],
            notes=new_activity.notes,
            created_at=new_activity.created_at.isoformat(),
            updated_at=new_activity.updated_at.isoformat(),
            uploaded_documents=uploaded_documents
        )
        
        # Construct success message
        success_message = f"Activity '{form.activity_type}' added successfully"
        if uploaded_documents:
            success_message += f" with {len(uploaded_documents)} document(s) uploaded"
        
        logger.info(f"Successfully created activity {new_activity.id} for site selection site {form.site_selection_site_id}")
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=success_message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error adding site selection activity: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding site selection activity: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    from fastapi import UploadFile as FastAPIUploadFile
    from io import BytesIO
    from PIL import Image

    class MockUploadFile(FastAPIUploadFile):
        def __init__(self, filename: str = "test.jpg"):
            # Create a valid test image programmatically
            test_image = Image.new('RGB', (100, 100), color='blue')
            
            # Save to BytesIO as JPEG
            image_buffer = BytesIO()
            test_image.save(image_buffer, format='JPEG', quality=90)
            image_bytes = image_buffer.getvalue()
            
            # Reset buffer position
            image_buffer.seek(0)
            
            # Initialize with proper parameters
            super().__init__(
                file=image_buffer,
                filename=filename,
                headers={"content-type": "image/jpeg"}
            )
            self._content = image_bytes
        
        async def read(self) -> bytes:
            return self._content
        
    # Create test form data
    mock_file = MockUploadFile("site_test.jpg")
    
    # Test photo upload
    mock_file_1 = MockUploadFile("test_1.jpg")
    mock_file_2 = MockUploadFile("test_2.jpg")
    mock_file_3 = MockUploadFile("test_3.jpg")
    
    # Test 1: Regular activity without documents
    request_regular = AddSiteSelectionActivityForm(
        user_id=55,
        org_id=1,
        site_selection_site_id=1,
        activity_type="note",
        activity_detail="Initial site assessment notes",
        activity_info={
            "assessment_type": "preliminary",
            "reviewer": "Dr. Smith"
        },
        priority="medium",
        tags=["assessment", "preliminary"],
        notes="Site shows good potential for the study",
        # documents=[
        #     DocumentUploadInfo(
        #         file=mock_file_1,
        #         description="Site CV"
        #     ),
        #     DocumentUploadInfo(
        #         file=mock_file_2,
        #         description="Facility Overview"
        #     ),
        #     DocumentUploadInfo(
        #         file=mock_file_3,
        #         description="Regulatory Documents"
        #     )
        # ]
    )
    
    print("Testing regular activity:")
    result1 = test_handler(handler, request_regular, stage='dev')
    print(result1)