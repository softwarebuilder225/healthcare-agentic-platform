import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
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
from common.sqlalchemy_models.sites.site import KitsaSite
from common.utils.config_settings import get_settings
from common.utils.utils_documents import (
    validate_document_file, upload_document_to_s3,
    generate_random_key, get_site_activity_prefix
)

logger = logging.getLogger(__name__)
settings = get_settings()


# ============================================
# PYDANTIC MODELS
# ============================================

class DocumentUploadInfo(BaseModel):
    """Individual document information"""
    file: UploadFile
    description: Optional[str] = Field(None, description="Document description")
    
    model_config = {
        "arbitrary_types_allowed": True
    }


class AddSiteSelectionActivityForm(BaseModel):
    """Request model for adding an activity"""
    site_selection_site_id: int
    trial_id: int
    module_id: int
    user_id: Optional[int] = None
    org_id: Optional[int] = None
    is_kitsa_admin: bool = False
    activity_type: str
    activity_detail: Optional[str] = None
    activity_info: Optional[Dict[str, Any]] = None
    priority: Optional[str] = "medium"
    tags: Optional[List[str]] = None
    notes: Optional[str] = None
    documents: Optional[List[DocumentUploadInfo]] = None
    
    model_config = {
        "arbitrary_types_allowed": True
    }


class DocumentInfo(BaseModel):
    """Information about uploaded document"""
    document_id: int
    document_type: str
    file_name: str
    file_path: str
    file_size: Optional[int] = None
    mime_type: Optional[str] = None
    description: Optional[str] = None


class AddedActivityResponse(BaseModel):
    """Response model for added activity"""
    id: int
    site_selection_site_id: int
    activity_type: str
    activity_detail: Optional[str] = None
    activity_info: Dict[str, Any] = {}
    priority: str
    tags: List[str] = []
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    uploaded_documents: List[DocumentInfo] = []


# ============================================
# HANDLER
# ============================================

async def handler(
    form: Optional[AddSiteSelectionActivityForm], 
    db: DBSession,
    error: Optional[str] = None
):
    """Main handler for adding site selection activities"""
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
                    message="Access denied: insufficient permissions to add site activities",
                    data=None,
                )

        # Verify site exists
        site_query = select(
            MySiteSelectionSites
        ).where(
            MySiteSelectionSites.id == form.site_selection_site_id,
            MySiteSelectionSites.trial_id == form.trial_id,
            MySiteSelectionSites.module_id == form.module_id,
        )
        
        result = await db.execute(site_query)
        site_data = result.scalar_one_or_none()
        
        if not site_data:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection site not found",
                data=None
            )
        
        site_selection_site = site_data
        
        # Validate priority
        priority_enum = PriorityType.MEDIUM
        if form.priority:
            try:
                priority_enum = PriorityType(form.priority.lower())
            except ValueError:
                valid_priorities = [e.value for e in PriorityType]
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid priority: '{form.priority}'. Valid priorities: {', '.join(valid_priorities)}",
                    data=None
                )
        
        # Validate documents if provided
        if form.documents:
            for doc in form.documents:
                try:
                    validate_document_file(doc.file)
                except ValueError as e:
                    return StandardResponse(
                        status=ResponseStatus.ERROR,
                        message=f"Invalid file '{doc.file.filename}': {str(e)}",
                        data=None
                    )
        
        # Remove duplicate tags
        unique_tags = list(set(form.tags)) if form.tags else []
        
        # Create activity
        new_activity = SiteSelectionActivity(
            site_selection_site_id=form.site_selection_site_id,
            activity_type=form.activity_type,
            activity_detail=form.activity_detail,
            activity_info=form.activity_info or {},
            priority=priority_enum,
            tags=unique_tags,
            notes=form.notes
        )
        
        db.add(new_activity)
        await db.flush()
        
        logger.info(f"Created activity {new_activity.id}")
        
        # Handle document uploads
        uploaded_documents = []
        if form.documents:
            for document in form.documents:
                try:
                    file = document.file
                    description = document.description or ""
                    
                    file_data = await file.read()
                    file_size = len(file_data)
                    await file.seek(0)
                    
                    if file_size == 0:
                        raise ValueError(f"File '{file.filename}' is empty")
                    
                    if file_size > settings.DOCUMENT_MAX_FILE_SIZE:
                        max_mb = settings.DOCUMENT_MAX_FILE_SIZE / (1024 * 1024)
                        raise ValueError(f"File exceeds {max_mb:.1f}MB limit")
                    
                    upload_key = generate_random_key()
                    s3_prefix = get_site_activity_prefix(
                        trial_id=form.trial_id,
                        module_id=form.module_id,
                        site_id=site_selection_site.site_id,
                        activity_id=new_activity.id
                    )
                    s3_key = f"{s3_prefix}{upload_key}_{file.filename}"
                    
                    upload_success = upload_document_to_s3(
                        file_data=file_data,
                        key=s3_key,
                        content_type=file.content_type or "application/octet-stream"
                    )
                    
                    if not upload_success:
                        raise Exception("Failed to upload to S3")
                    
                    new_document = SiteSelectionActivityDocument(
                        activity_id=new_activity.id,
                        document_type="site activity document",
                        file_name=file.filename,
                        file_path=s3_key,
                        file_size=file_size,
                        mime_type=file.content_type or "application/octet-stream",
                        description=description
                    )
                    db.add(new_document)
                    await db.flush()
                    
                    uploaded_documents.append(DocumentInfo(
                        document_id=new_document.id,
                        document_type=new_document.document_type,
                        file_name=new_document.file_name,
                        file_path=new_document.file_path,
                        file_size=new_document.file_size,
                        mime_type=new_document.mime_type,
                        description=new_document.description
                    ))
                    
                    logger.info(f"Uploaded {file.filename} (ID: {new_document.id})")
                    
                except Exception as e:
                    logger.error(f"Error uploading {document.file.filename}: {str(e)}", exc_info=True)
                    await db.rollback()
                    return StandardResponse(
                        status=ResponseStatus.ERROR,
                        message=f"Error uploading '{document.file.filename}': {str(e)}",
                        data=None
                    )
        
        await db.commit()
        
        response = AddedActivityResponse(
            id=new_activity.id,
            site_selection_site_id=new_activity.site_selection_site_id,
            activity_type=new_activity.activity_type,
            activity_detail=new_activity.activity_detail,
            activity_info=new_activity.activity_info or {},
            priority=new_activity.priority.value,
            tags=new_activity.tags or [],
            notes=new_activity.notes,
            created_at=new_activity.created_at.isoformat(),
            updated_at=new_activity.updated_at.isoformat(),
            uploaded_documents=uploaded_documents
        )
        
        success_message = f"Activity '{form.activity_type}' added successfully"
        if uploaded_documents:
            success_message += f" with {len(uploaded_documents)} document(s)"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=success_message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error adding activity: {str(e)}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding activity: {str(e)}",
            data=None
        )


# ============================================
# TESTING
# ============================================

if __name__ == "__main__":
    import os
    from common.utils.utils_test import test_handler
    from fastapi import UploadFile as FastAPIUploadFile
    from io import BytesIO
    from PIL import Image

    class MockUploadFile(FastAPIUploadFile):
        """Mock UploadFile for testing"""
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
    
    # Create test files
    mock_file_1 = MockUploadFile("test_1.jpg")
    mock_file_2 = MockUploadFile("test_2.jpg")
    mock_file_3 = MockUploadFile("test_3.jpg")
    
    # # Test 1: Activity with document uploads
    print("\n=== Test 1: Document Upload Activity ===")
    request_with_docs = AddSiteSelectionActivityForm(
        user_id=61,
        org_id=1,
        trial_id=5,
        module_id=18,
        site_selection_site_id=3,
        activity_type="preliminary site assessment",
        activity_detail="Uploading preliminary site assessment documents",
        activity_info={
            "date": "2024-10-01",
            "reviewer": "Dr. Smith"
        },
        priority="high",
        tags=["assessment", "preliminary"],
        notes="Site shows good potential for the study",
        documents=[
            DocumentUploadInfo(
                file=mock_file_1,
                description="Site CV"
            ),
            DocumentUploadInfo(
                file=mock_file_2,
                description="Facility Overview"
            ),
            DocumentUploadInfo(
                file=mock_file_3,
                description="Regulatory Documents"
            )
        ]
    )
    
    result1 = test_handler(handler, request_with_docs, stage='dev', db="t")
    print(result1)
    
    # # Test 2: Activity without documents (note type)
    # print("\n=== Test 2: Note Activity (No Documents) ===")
    # request_note = AddSiteSelectionActivityForm(
    #     user_id=61,
    #     org_id=1,
    #     trial_id=5,
    #     module_id=18,
    #     site_selection_site_id=3,
    #     activity_type="note",
    #     activity_detail="Initial site screening call completed",
    #     activity_info={
    #         "date": "2024-10-05",
    #         "contact_person": "Dr. Johnson",
    #         "call_duration": "30 minutes"
    #     },
    #     priority="medium",
    #     tags=["screening", "initial_contact"],
    #     notes="Site is interested and meets basic criteria"
    # )
    
    # result2 = test_handler(handler, request_note, stage='dev', db="t")
    # print(result2)
    
    # Test 3: Activity with minimal fields
    # print("\n=== Test 3: Minimal Activity ===")
    # request_minimal = AddSiteSelectionActivityForm(
    #     user_id=61,
    #     org_id=1,
    #     trial_id=5,
    #     module_id=18,
    #     site_selection_site_id=3,
    #     activity_type="custom activity",
    #     activity_detail="Status changed to under review"
    # )
    
    # result3 = test_handler(handler, request_minimal, stage='dev',db="t")
    # print(result3)
