import logging
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, delete
from fastapi import UploadFile

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import (
    MySiteSelectionSites,
    SiteSelectionActivity,
    SiteSelectionActivityDocument
)
from common.sqlalchemy_models.my_trials.site_selection.enum import PriorityType
from common.utils.utils_documents import (
    validate_document_file, upload_document_to_s3, 
    list_document_objects, delete_s3_objects, generate_random_key,
    get_site_activity_prefix
)
from common.utils.config_settings import get_settings


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# Get application settings
settings = get_settings()


class DocumentUploadInfo(BaseModel):
    """Individual document information for adding"""
    file: UploadFile
    description: Optional[str] = Field(None, description="Document description")


class EditSiteSelectionActivityForm(BaseModel):
    """Request model for editing a site selection activity"""
    
    site_selection_site_id  : int = Field(..., description="Site Selection Site ID")
    activity_id             : int = Field(..., description="Activity ID to edit")

    user_id                 : Optional[int] = Field(None, description="ID of the user editing the activity")
    org_id                  : Optional[int] = Field(None, description="Organization ID")
    trial_id                : int = Field(..., description="Trial ID (for permission check)")
    module_id               : int = Field(..., description="Site Selection module ID (for permission check)")
    is_kitsa_admin          : bool = Field(False, description="Whether the user is a Kitsa admin")

    # Fields that can be updated
    activity_type           : Optional[str] = Field(None, description="Type of activity")
    activity_detail         : Optional[str] = Field(None, description="Brief description of the activity")
    activity_info           : Optional[Dict[str, Any]] = Field(None, description="Additional structured information about the activity")
    priority                : Optional[str] = Field(None, description="Activity priority level")
    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    # Document management
    documents               : Optional[List[DocumentUploadInfo]] = Field(None, description="List of new documents to add")
    delete_document_ids     : Optional[List[int]] = Field(None, description="List of document IDs to delete")

    @field_validator('documents')
    @classmethod
    def validate_documents_to_add(cls, v, info):
        if v:
            # Check max documents (e.g., 10)
            if len(v) > 10:
                raise ValueError("Maximum of 10 documents allowed per operation")
            
            # Validate each document
            for idx, doc in enumerate(v):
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
                "activity_id": 101,
                "activity_detail": "Updated site qualification documents",
                "activity_info": {
                    "upload_reason": "Updated assessment",
                    "reviewer": "Dr. Johnson"
                },
                "priority": "high",
                "tags": ["qualification", "documents", "updated"],
                "notes": "Documents have been reviewed and updated",
                "documents": [
                    {
                        "file": "UploadFile(...)",
                        "description": "Additional regulatory document"
                    }
                ]
            }
        }
    }


class DocumentInfo(BaseModel):
    """Information about a document"""
    document_id             : int
    document_type           : str
    file_name               : str
    file_path               : str
    file_size               : Optional[int] = None
    mime_type               : Optional[str] = None
    description             : Optional[str] = None


class EditedActivityResponse(BaseModel):
    """Response model for edited activity"""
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
    
    # Document information
    documents               : List[DocumentInfo] = []


async def handler(
    form: Optional[EditSiteSelectionActivityForm], 
    db: DBSession,
    error: Optional[str] = None
):
    """Main handler for editing site selection activities"""
    try:
        if error:
            logger.error(f"Request parsing error: {error}")
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )
        
        if form is None:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Invalid request data",
                data=None
            )
        
        if not form.org_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Organization ID is required",
                data=None
            )

        # ── Permission check ─────────────────────────────────────────────
        if not form.is_kitsa_admin:
            checker = PermissionChecker(db)
            has_access, _ = await checker.check_module_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                required_level=AccessLevel.MEMBER,
            )
            if not has_access:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Access denied: insufficient permissions to edit site activities",
                    data=None,
                )

        # Verify the site selection site exists
        site_selection_site_query = select(MySiteSelectionSites).where(
            MySiteSelectionSites.id == form.site_selection_site_id,
            MySiteSelectionSites.trial_id == form.trial_id,
            MySiteSelectionSites.module_id == form.module_id,
        )
        
        site_selection_result = await db.execute(site_selection_site_query)
        site_data = site_selection_result.scalar_one_or_none()

        if not site_data:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection site not found",
                data=None
            )

        site_selection_site = site_data

        # Find the activity by ID and site_selection_site_id
        activity_query = select(SiteSelectionActivity).where(
            SiteSelectionActivity.id == form.activity_id,
            SiteSelectionActivity.site_selection_site_id == form.site_selection_site_id
        )
        
        activity_result = await db.execute(activity_query)
        activity = activity_result.scalar_one_or_none()

        if not activity:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Activity not found or does not belong to the specified site",
                data=None
            )
        
        # Update activity type if provided
        if form.activity_type is not None:
            activity.activity_type = form.activity_type

        # Update activity detail if provided
        if form.activity_detail is not None:
            activity.activity_detail = form.activity_detail
        
        # Update activity info if provided
        if form.activity_info is not None:
            activity.activity_info = form.activity_info
        
        # Update priority if provided
        if form.priority is not None:
            try:
                priority_enum = PriorityType(form.priority)
                activity.priority = priority_enum
            except ValueError:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid priority: {form.priority}. Valid priorities: {[e.value for e in PriorityType]}",
                    data=None
                )
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            activity.tags = list(set(form.tags))
        
        # Update notes if provided
        if form.notes is not None:
            activity.notes = form.notes

        await db.flush() # Ensure activity.id is available

        # Handle document deletions if specified
        if form.delete_document_ids:
            logger.info(f"Processing deletion of {len(form.delete_document_ids)} documents")
            
            # Get the documents to delete
            docs_to_delete_query = select(SiteSelectionActivityDocument).where(
                SiteSelectionActivityDocument.activity_id == form.activity_id,
                SiteSelectionActivityDocument.id.in_(form.delete_document_ids)
            )
            
            docs_to_delete_result = await db.execute(docs_to_delete_query)
            docs_to_delete = docs_to_delete_result.scalars().all()
            
            if docs_to_delete:
                # Delete from S3
                s3_keys_to_delete = [doc.file_path for doc in docs_to_delete]
                if s3_keys_to_delete:
                    logger.info(f"Deleting {len(s3_keys_to_delete)} documents from S3")
                    delete_s3_objects(s3_keys_to_delete)
                    logger.info("S3 documents deleted successfully")
                
                # Delete from database
                delete_stmt = delete(SiteSelectionActivityDocument).where(
                    SiteSelectionActivityDocument.activity_id == form.activity_id,
                    SiteSelectionActivityDocument.id.in_(form.delete_document_ids)
                )
                await db.execute(delete_stmt)
                logger.info(f"Deleted {len(docs_to_delete)} document records from database")

        # Handle document additions if specified
        if form.documents:
            logger.info(f"Processing addition of {len(form.documents)} new documents")
            
            # Validate and upload new documents
            for document in form.documents:
                print(f"Processing document: {document.file.filename}")

                file = document.file
                description = document.description or ""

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
                        trial_id=site_selection_site.trial_id,
                        module_id=site_selection_site.module_id,
                        site_id=site_selection_site.site_id,
                        activity_id=activity.id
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
                        activity_id=activity.id,
                        document_type="site activity document",
                        file_name=file.filename,
                        file_path=s3_key,
                        file_size=file_size,
                        mime_type=file.content_type or "application/octet-stream",
                        description=description
                    )
                    db.add(new_document)
                    await db.flush()  # Flush to get the ID

                    logger.info(f"Successfully uploaded document '{file.filename}' to S3 with key '{s3_key}'")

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
        await db.refresh(activity)

        # Get updated list of documents
        docs_query = select(SiteSelectionActivityDocument).where(
            SiteSelectionActivityDocument.activity_id == activity.id
        )
        docs_result = await db.execute(docs_query)
        current_documents = docs_result.scalars().all()
        
        document_list = [
            DocumentInfo(
                document_id=doc.id,
                document_type=doc.document_type,
                file_name=doc.file_name,
                file_path=doc.file_path,
                file_size=doc.file_size,
                mime_type=doc.mime_type,
                description=doc.description
            )
            for doc in current_documents
        ]
        
        # Prepare response
        response = EditedActivityResponse(
            id=activity.id,
            site_selection_site_id=activity.site_selection_site_id,
            activity_type=activity.activity_type,
            activity_detail=activity.activity_detail,
            activity_info=activity.activity_info or {},
            priority=activity.priority.value,
            tags=activity.tags or [],
            notes=activity.notes,
            created_at=activity.created_at.isoformat(),
            updated_at=activity.updated_at.isoformat(),
            documents=document_list
        )

        # Construct success message
        success_message = "Activity updated successfully"
        logger.info(f"Successfully updated activity {activity.id} for site selection site {form.site_selection_site_id}")
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=success_message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error updating site selection activity: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating site selection activity: {str(e)}",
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

    # # Test 1: Edit activity with document additions
    mock_file_new = MockUploadFile("additional_doc.jpg")
    
    request_add_docs = EditSiteSelectionActivityForm(
        user_id=55,
        org_id=1,
        site_selection_site_id=5,
        activity_id=41,
        activity_detail="Updated preliminary site assessment documents",
        priority="high",
        tags=["assessment", "comprehensive", "updated"],
        notes="updated regulatory documents",
        documents=[
            DocumentUploadInfo(
                file=mock_file_new,
                description="Updated regulatory compliance document"
            )
        ],
        delete_document_ids=[55]  # Example document IDs to delete

    )

    print("Testing edit activity with document updates:")
    result1 = test_handler(handler, request_add_docs, stage='dev', db="t")
    print(result1)
    
    # Test 2: Edit activity without document additions (just updates)
    # request_remove_docs = EditSiteSelectionActivityForm(
    #     user_id=61,
    #     org_id=1,
    #     trial_id=5,
    #     module_id=18,
    #     site_selection_site_id=3,
    #     activity_id=1,
    #     activity_type="document_upload",
    #     activity_detail="Updated preliminary site assessment documents - testing",
    #     activity_info={
    #         "date": "2025-10-23",
    #         "reviewer": "Dr. Smith"
    #     },
    #     notes="updated notes for testing"
    # )

    # print("\nTesting edit activity without document updates:")
    # result2 = test_handler(handler, request_remove_docs, stage='dev', db="t")
    # print(result2)