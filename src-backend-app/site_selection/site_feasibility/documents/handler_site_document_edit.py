import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from fastapi import UploadFile

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionDocument
from common.utils.utils_documents import (
    validate_document_file, upload_document_to_s3,
    delete_s3_objects, generate_random_key, get_site_selection_document_prefix
)
from common.utils.utils_user_details import _get_user_details
from common.utils.config_settings import get_settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# Get application settings
settings = get_settings()


class EditSiteSelectionDocumentForm(BaseModel):
    """Request model for editing a site selection document"""
    
    site_selection_id               : int = Field(..., description="Site Selection ID")
    document_id                     : int = Field(..., description="Document ID to edit")

    user_id                         : Optional[int] = Field(None, description="ID of the user editing the document")
    org_id                          : Optional[int] = Field(None, description="Organization ID")
    trial_id    : Optional[int] = Field(None, description="Trial ID (for permission check)")
    module_id   : Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
    is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

    # Fields that can be updated
    title                           : Optional[str] = Field(None, description="Document title")
    version_number                  : Optional[float] = Field(None, description="Document version number")
    document_type                   : Optional[str] = Field(None, description="Type of document")
    description                     : Optional[str] = Field(None, description="Document description")

    # Optional file replacement
    replace_file                    : Optional[UploadFile] = Field(None, description="New file to replace existing document")
    
    model_config = {
        "arbitrary_types_allowed": True,
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_id": 789,
                "document_id": 101,
                "title": "Updated Study Protocol",
                "version_number": 2.1,
                "document_type": "protocol",
                "description": "Updated study protocol with amendments"
            }
        }
    }

class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_thumbnail_url: Optional[str] = None


class EditedDocumentResponse(BaseModel):
    """Response model for edited document"""
    id                  : int
    site_selection_id   : int
    title               : str
    version_number      : float
    document_type       : str
    file_name           : str
    file_path           : str
    file_size           : Optional[int] = None
    mime_type           : Optional[str] = None
    description         : Optional[str] = None

    created_at          : str
    created_by          : Optional[int] = None
    created_by_details  : Optional[UserDetail] = None
    updated_at          : str
    updated_by          : Optional[int] = None
    updated_by_details  : Optional[UserDetail] = None

    # Indicate if file was replaced
    file_replaced      : bool = False


async def handler(
    form: Optional[EditSiteSelectionDocumentForm],
    db: DBSession,
    error: Optional[str] = None
):
    """Main handler for editing site selection documents"""
    try:
        # Handle parsing errors from route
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
        if not form.is_kitsa_admin and form.trial_id and form.module_id:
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
                    message="Access denied: insufficient permissions to perform this action",
                    data=None,
                )

        # Verify the site selection exists
        site_selection_query = (
            select(MySiteSelection)
            .where(
                MySiteSelection.id == form.site_selection_id,
                MySiteSelection.org_id == form.org_id
            )
            .options(selectinload(MySiteSelection.team_members))
        )
        
        site_selection_result = await db.execute(site_selection_query)
        site_selection = site_selection_result.scalar_one_or_none()
        
        if not site_selection:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection not found",
                data=None
            )
        
        # Verify user is part of the team
        if not form.user_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="User ID is required",
                data=None
            )
        else:
            team_member_ids = [member.user_id for member in site_selection.team_members]
            if form.user_id not in team_member_ids:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="User is not a member of the site selection team",
                    data=None
                )
        
        # Find the document by ID and verify it belongs to this site selection
        document_query = select(SiteSelectionDocument).where(
            SiteSelectionDocument.id == form.document_id,
            SiteSelectionDocument.site_selection_id == form.site_selection_id
        )
        
        document_result = await db.execute(document_query)
        document = document_result.scalar_one_or_none()
        
        if not document:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Document not found or does not belong to the specified site selection",
                data=None
            )
        
        # Track if file was replaced
        file_replaced = False
        old_file_path = None
        
        # Update document metadata fields if provided
        if form.title is not None:
            document.title = form.title
        
        if form.version_number is not None:
            if form.version_number <= 0:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Version number must be greater than 0",
                    data=None
                )
            document.version_number = form.version_number
        
        if form.document_type is not None:
            document.document_type = form.document_type
        
        if form.description is not None:
            document.description = form.description
        
        # Update updated_by field
        document.updated_by = form.user_id
        
        # Handle file replacement if provided
        if form.replace_file:
            logger.info(f"Replacing file for document {form.document_id}")
            
            file = form.replace_file
            
            # Validate the new file
            try:
                validate_document_file(file)
            except ValueError as e:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid file '{file.filename}': {str(e)}",
                    data=None
                )
            
            # Read file data
            file_data = await file.read()
            file_size = len(file_data)
            await file.seek(0)
            
            if file_size == 0:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"File '{file.filename}' is empty",
                    data=None
                )
            
            if file_size > settings.DOCUMENT_MAX_FILE_SIZE:
                max_mb = settings.DOCUMENT_MAX_FILE_SIZE / (1024 * 1024)
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"File exceeds {max_mb:.1f}MB limit",
                    data=None
                )
            
            # Store old file path for deletion
            old_file_path = document.file_path
            
            # Generate new S3 key
            upload_key = generate_random_key()
            s3_prefix = get_site_selection_document_prefix(
                org_id=form.org_id,
                site_selection_id=site_selection.id
            )
            s3_key = f"{s3_prefix}{upload_key}_{file.filename}"
            
            # Upload new file to S3
            upload_success = upload_document_to_s3(
                file_data=file_data,
                key=s3_key,
                content_type=file.content_type or "application/octet-stream"
            )
            
            if not upload_success:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Failed to upload new file to storage",
                    data=None
                )
            
            # Update document record with new file info
            document.file_name = file.filename
            document.file_path = s3_key
            document.file_size = file_size
            document.mime_type = file.content_type or "application/octet-stream"
            
            file_replaced = True
            
            logger.info(f"Successfully uploaded new file '{file.filename}' to S3 with key '{s3_key}'")
        
        # Flush changes to get updated timestamp
        await db.flush()
        await db.refresh(document)

        # Fetch user details for created_by and updated_by
        user_ids_to_fetch = set()
        if document.created_by:
            user_ids_to_fetch.add(document.created_by)
        if document.updated_by:
            user_ids_to_fetch.add(document.updated_by)

        user_details = await _get_user_details(db, list(user_ids_to_fetch))

        # Delete old file from S3 if file was replaced
        if file_replaced and old_file_path:
            try:
                logger.info(f"Deleting old file from S3: {old_file_path}")
                delete_s3_objects([old_file_path])
                logger.info("Old S3 file deleted successfully")
            except Exception as e:
                logger.error(f"Error deleting old S3 file: {str(e)}")
                # Continue even if old file deletion fails - new file is already uploaded
        
        # Commit all changes
        await db.commit()
        await db.refresh(document)
        
        # Prepare response
        response = EditedDocumentResponse(
            id=document.id,
            site_selection_id=document.site_selection_id,
            title=document.title,
            version_number=document.version_number,
            document_type=document.document_type,
            file_name=document.file_name,
            file_path=settings.s3_key_to_datastore_url(document.file_path) if document.file_path else None,
            file_size=document.file_size,
            mime_type=document.mime_type,
            description=document.description,
            created_at=document.created_at.isoformat(),
            created_by=document.created_by,
            created_by_details=user_details.get(document.created_by) if document.created_by else None,
            updated_at=document.updated_at.isoformat(),
            updated_by=document.updated_by,
            updated_by_details=user_details.get(document.updated_by) if document.updated_by else None,
            file_replaced=file_replaced
        )
        
        # Construct success message
        success_message = f"Document '{document.title}' updated successfully"
        if file_replaced:
            success_message += " (file replaced)"
        
        logger.info(f"Successfully updated document {document.id} for site selection {form.site_selection_id}")
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=success_message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error updating document: {str(e)}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating document: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    from fastapi import UploadFile as FastAPIUploadFile
    from io import BytesIO

    class MockUploadFile(FastAPIUploadFile):
        """Mock UploadFile for testing"""
        def __init__(self, filename: str = "test.pdf"):
            # Create a simple test file content
            test_content = b"Updated document content for " + filename.encode()
            
            # Create BytesIO buffer
            file_buffer = BytesIO(test_content)
            
            # Determine content type based on extension
            if filename.endswith('.pdf'):
                content_type = "application/pdf"
            elif filename.endswith('.jpg') or filename.endswith('.jpeg'):
                content_type = "image/jpeg"
            elif filename.endswith('.png'):
                content_type = "image/png"
            elif filename.endswith('.docx'):
                content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            else:
                content_type = "application/octet-stream"
            
            # Initialize with proper parameters
            super().__init__(
                file=file_buffer,
                filename=filename,
                headers={"content-type": content_type}
            )
            self._content = test_content
        
        async def read(self) -> bytes:
            return self._content
    
    # # Test 1: Update metadata only (no file replacement)
    # print("\n=== Test 1: Update Metadata Only ===")
    # request_metadata = EditSiteSelectionDocumentForm(
    #     user_id=55,
    #     org_id=1,
    #     site_selection_id=2,
    #     document_id=2,
    #     title="Informed Consent Form - Updated",
    #     version_number=2.0,
    #     description="Updated version of the informed consent form"
    # )
    
    # result1 = test_handler(handler, request_metadata, stage='dev')
    # print(result1)
    
    # # Test 2: Replace file only (keep metadata)
    # print("\n=== Test 2: Replace File Only ===")
    # mock_file = MockUploadFile("informed_consent_v2.0.pdf")

    # request_file_replace = EditSiteSelectionDocumentForm(
    #     user_id=55,
    #     org_id=1,
    #     site_selection_id=2,
    #     document_id=2,
    #     replace_file=mock_file
    # )
    
    # result2 = test_handler(handler, request_file_replace, stage='dev')
    # print(result2)
    
    # Test 3: Update both metadata and file
    print("\n=== Test 3: Update Metadata and Replace File ===")
    mock_file_new = MockUploadFile("investigator_brochure_v3.0.pdf")
    
    request_full_update = EditSiteSelectionDocumentForm(
        user_id=55,
        org_id=1,
        site_selection_id=2,
        document_id=3,
        title="Investigator Brochure v3.0",
        version_number=3.0,
        document_type="brochure",
        description="Major brochure update version 3.0",
        replace_file=mock_file_new
    )
    
    result3 = test_handler(handler, request_full_update, stage='dev')
    print(result3)