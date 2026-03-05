import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from fastapi import UploadFile
from sqlalchemy.orm import selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionDocument
from common.utils.config_settings import get_settings
from common.utils.utils_user_details import _get_user_details
from common.utils.utils_documents import (
    validate_document_file, upload_document_to_s3,
    generate_random_key, get_site_selection_document_prefix
)

logger = logging.getLogger(__name__)
settings = get_settings()


# PYDANTIC MODELS
class DocumentUploadInfo(BaseModel):
    """Individual document information for upload"""
    file                    : UploadFile
    title                   : str = Field(..., description="Document title")
    version_number          : float = Field(1.0, description="Document version number")
    document_type           : str = Field(..., description="Type of document (e.g., protocol, ICF, brochure)")
    description             : Optional[str] = Field(None, description="Document description")

    model_config = {
        "arbitrary_types_allowed": True
    }


class AddSiteSelectionDocumentsForm(BaseModel):
    """Request model for adding documents to site selection"""
    site_selection_id           : int
    user_id                     : Optional[int] = None
    org_id                      : Optional[int] = None
    trial_id    : Optional[int] = Field(None, description="Trial ID (for permission check)")
    module_id   : Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
    is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")
    documents                   : List[DocumentUploadInfo]

    model_config = {
        "arbitrary_types_allowed": True
    }

class UserDetail(BaseModel):
    """Basic user details"""
    name                        : str
    email                       : Optional[str] = None
    profile_photo_thumbnail_url : Optional[str] = None

class DocumentInfo(BaseModel):
    """Information about uploaded document"""
    document_id         : int
    title               : str
    version_number      : float
    document_type       : str
    file_name           : str
    file_path           : str
    file_size           : Optional[int] = None
    mime_type           : Optional[str] = None
    description         : Optional[str] = None

    created_at         : str
    created_by         : Optional[int] = None
    created_by_details : Optional[UserDetail] = None    
    updated_at         : str
    updated_by         : Optional[int] = None
    updated_by_details : Optional[UserDetail] = None


class AddedDocumentsResponse(BaseModel):
    """Response model for added documents"""
    site_selection_id           : int
    site_selection_uq_id        : str
    uploaded_documents          : List[DocumentInfo] = []


async def handler(
    form: Optional[AddSiteSelectionDocumentsForm], 
    db: DBSession,
    error: Optional[str] = None
):
    """Main handler for adding site selection documents"""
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

        if not form.documents or len(form.documents) == 0:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="At least one document is required",
                data=None
            )
        
        # Verify site selection exists
        site_selection_query = (
            select(MySiteSelection)
            .where(
                MySiteSelection.id == form.site_selection_id,
                MySiteSelection.org_id == form.org_id
            )
            .options(selectinload(MySiteSelection.team_members))
        )
        
        result = await db.execute(site_selection_query)
        site_selection = result.scalar_one_or_none()
        
        if not site_selection:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection not found",
                data=None
            )

        # verify user details
        if not form.user_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="User ID is required",
                data=None
            )
        else:
            # check if user is part of the site selection team
            team_member_ids = [member.user_id for member in site_selection.team_members]
            if form.user_id not in team_member_ids:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="User is not a member of the site selection team",
                    data=None
                )

        # Validate all documents before processing
        for doc in form.documents:
            try:
                validate_document_file(doc.file)
            except ValueError as e:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid file '{doc.file.filename}': {str(e)}",
                    data=None
                )
        
        # Validate version numbers
        for doc in form.documents:
            if doc.version_number <= 0:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid version number for '{doc.file.filename}': must be greater than 0",
                    data=None
                )
        
        # Fetch user detail
        user_detail = await _get_user_details(db, [form.user_id])
        
        # Process document uploads
        uploaded_documents = []
        for document in form.documents:
            try:
                file = document.file
                
                # Read file data
                file_data = await file.read()
                file_size = len(file_data)
                await file.seek(0)
                
                if file_size == 0:
                    raise ValueError(f"File '{file.filename}' is empty")
                
                if file_size > settings.DOCUMENT_MAX_FILE_SIZE:
                    max_mb = settings.DOCUMENT_MAX_FILE_SIZE / (1024 * 1024)
                    raise ValueError(f"File exceeds {max_mb:.1f}MB limit")
                
                # Generate S3 key
                upload_key = generate_random_key()
                s3_prefix = get_site_selection_document_prefix(
                    org_id=form.org_id,
                    site_selection_id=site_selection.id
                )
                s3_key = f"{s3_prefix}{upload_key}_{file.filename}"
                
                # Upload to S3
                upload_success = upload_document_to_s3(
                    file_data=file_data,
                    key=s3_key,
                    content_type=file.content_type or "application/octet-stream"
                )
                
                if not upload_success:
                    raise Exception("Failed to upload to S3")
                
                # Create database record
                new_document = SiteSelectionDocument(
                    site_selection_id=site_selection.id,
                    title=document.title,
                    version_number=document.version_number,
                    document_type=document.document_type,
                    file_name=file.filename,
                    file_path=s3_key,
                    file_size=file_size,
                    mime_type=file.content_type or "application/octet-stream",
                    description=document.description,
                    created_by=form.user_id,
                )
                db.add(new_document)
                await db.flush()
                
                uploaded_documents.append(DocumentInfo(
                    document_id=new_document.id,
                    title=new_document.title,
                    version_number=new_document.version_number,
                    document_type=new_document.document_type,
                    file_name=new_document.file_name,
                    file_path=new_document.file_path,
                    file_size=new_document.file_size,
                    mime_type=new_document.mime_type,
                    description=new_document.description,
                    created_at=new_document.created_at.isoformat(),
                    created_by=new_document.created_by,
                    created_by_details=user_detail.get(form.user_id),
                    updated_at=new_document.updated_at.isoformat(),
                    updated_by=new_document.updated_by,
                    updated_by_details=user_detail.get(new_document.updated_by) if new_document.updated_by else None
                ))
                
                logger.info(f"Uploaded document '{document.title}' v{document.version_number} (ID: {new_document.id})")
                
            except Exception as e:
                logger.error(f"Error uploading {document.file.filename}: {str(e)}", exc_info=True)
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Error uploading '{document.file.filename}': {str(e)}",
                    data=None
                )
        
        await db.commit()
        
        response = AddedDocumentsResponse(
            site_selection_id=site_selection.id,
            site_selection_uq_id=site_selection.site_selection_uq_id,
            uploaded_documents=uploaded_documents
        )
        
        success_message = f"Successfully uploaded {len(uploaded_documents)} document(s) to site selection"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=success_message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error adding documents: {str(e)}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding documents: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    from fastapi import UploadFile as FastAPIUploadFile
    from io import BytesIO
    from PIL import Image

    class MockUploadFile(FastAPIUploadFile):
        """Mock UploadFile for testing"""
        def __init__(self, filename: str = "test.pdf"):
            # Create a simple test file content
            test_content = b"Test document content for " + filename.encode()
            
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
    
    # Create test files
    mock_protocol = MockUploadFile("study_protocol_v2.0.pdf")
    mock_icf = MockUploadFile("informed_consent_v1.5.pdf")
    mock_brochure = MockUploadFile("investigator_brochure.pdf")
    
    # Test 1: Upload multiple documents
    print("\n=== Test 1: Upload Multiple Documents ===")
    request_multiple = AddSiteSelectionDocumentsForm(
        user_id=55,
        org_id=1,
        site_selection_id=2,
        documents=[
            DocumentUploadInfo(
                file=mock_protocol,
                title="Study Protocol",
                version_number=1.0,
                document_type="protocol",
                description="Main study protocol document version 2.0"
            ),
            DocumentUploadInfo(
                file=mock_icf,
                title="Informed Consent Form",
                version_number=1.1,
                document_type="ICF",
                description="Patient informed consent form"
            ),
            DocumentUploadInfo(
                file=mock_brochure,
                title="Investigator Brochure",
                version_number=1.2,
                document_type="brochure",
                description="Investigator's brochure for study drug"
            )
        ]
    )
    
    result1 = test_handler(handler, request_multiple, stage='dev')
    print(result1)
    
  