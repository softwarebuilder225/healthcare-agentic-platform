import logging
from typing     import List, Dict, Any, Optional
from pydantic   import BaseModel, Field, EmailStr
from sqlalchemy import select
from fastapi    import UploadFile

from common.db.dependencies                                     import DBSession
from common.models.api_models                                   import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection  import MySiteTeamMember
from common.sqlalchemy_models.sites.site                        import KitsaSite
from common.utils.config_settings                               import get_settings
from common.utils.utils_documents                               import (
                                                                    validate_document_file, upload_document_to_s3,
                                                                    generate_random_key
                                                                )

logger = logging.getLogger(__name__)
settings = get_settings()


# ============================================
# PYDANTIC MODELS
# ============================================

class AddMySiteTeamMemberForm(BaseModel):
    """Request model for adding a team member to a site"""
    site_id: int
    user_id: Optional[int] = None
    org_id: Optional[int] = None
    
    # Personal Information
    first_name: str = Field(..., description="First name of team member")
    last_name: str = Field(..., description="Last name of team member")
    middle_name: Optional[str] = Field(None, description="Middle name")
    title: Optional[str] = Field(None, description="Title (Dr., Prof., etc.)")
    email: Optional[EmailStr] = Field(None, description="Email address")
    phone: Optional[str] = Field(None, description="Phone number")
    mobile_phone: Optional[str] = Field(None, description="Mobile phone number")
    
    # Role and Status
    department: Optional[str] = Field(None, description="Department")
    role: str = Field(..., description="Role at the site")
    job_title: Optional[str] = Field(None, description="Job title")
    is_active: Optional[bool] = Field(True, description="Is the team member active")
    
    # Qualifications
    credentials: Optional[List[str]] = Field(None, description="Credentials (MD, PhD, RN, etc.)")
    qualifications: Optional[Dict[str, Any]] = Field(None, description="Additional qualifications")
    social_profiles: Optional[Dict[str, Any]] = Field(None, description="Social media profiles")
    
    # CV Information
    cv_url: Optional[str] = Field(None, description="URL to CV document")
    cv_filename: Optional[str] = Field(None, description="CV filename")
    cv_info: Optional[List[str]] = Field(None, description="CV information")
    
    # Metadata
    tags: Optional[List[str]] = Field(None, description="Tags for categorization")
    notes: Optional[str] = Field(None, description="Additional notes")
    external_references: Optional[Dict[str, Any]] = Field(None, description="External references")
    
    # CV file upload (handled separately)
    cv_file: Optional[UploadFile] = None
    
    model_config = {
        "arbitrary_types_allowed": True,
        "json_schema_extra": {
            "example": {
                "site_id": 123,
                "first_name": "John",
                "last_name": "Doe",
                "middle_name": "A",
                "title": "Dr.",
                "email": "john.doe@example.com",
                "phone": "+1-555-0100",
                "mobile_phone": "+1-555-0101",
                "department": "Oncology",
                "role": "Principal Investigator",
                "job_title": "Chief Oncologist",
                "credentials": ["MD", "PhD"],
                "tags": ["oncology", "clinical-trials"],
                "notes": "Experienced in phase III trials"
            }
        }
    }


class MySiteTeamMemberResponse(BaseModel):
    """Response model for team member"""
    id: int
    site_id: int
    first_name: str
    last_name: str
    middle_name: Optional[str] = None
    title: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    mobile_phone: Optional[str] = None
    department: Optional[str] = None
    role: str
    job_title: Optional[str] = None
    is_active: bool
    credentials: List[str] = []
    qualifications: Dict[str, Any] = {}
    social_profiles: Dict[str, Any] = {}
    cv_url: Optional[str] = None
    cv_filename: Optional[str] = None
    cv_info: List[str] = []
    tags: List[str] = []
    notes: Optional[str] = None
    external_references: Dict[str, Any] = {}
    full_name: str
    display_name: str
    created_at: str
    updated_at: str


# ============================================
# HANDLER
# ============================================

async def handler(
    form: Optional[AddMySiteTeamMemberForm], 
    db: DBSession,
    error: Optional[str] = None
):
    """Main handler for adding site team members"""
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
        
        # Verify site exists
        site_query = select(KitsaSite).where(
            KitsaSite.id == form.site_id
        )
        
        result = await db.execute(site_query)
        site = result.scalar_one_or_none()
        
        if not site:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site not found",
                data=None
            )
        
        # Handle CV file upload if provided
        cv_url = form.cv_url
        cv_filename = form.cv_filename
        
        if form.cv_file:
            try:
                # Validate the file
                validate_document_file(form.cv_file)
                
                # Read file bytes
                file_bytes = await form.cv_file.read()

                # Generate S3 key for CV (org-scoped path)
                random_key = generate_random_key()
                raw_key = f"my-site-team-members/{form.site_id}/cv/{random_key}_{form.cv_file.filename}"
                s3_key = settings.get_org_s3_key(raw_key)
                
                # Upload to S3
                upload_success = upload_document_to_s3(
                    file_data=file_bytes,
                    key=s3_key,
                    content_type=form.cv_file.content_type or "application/octet-stream"
                )

                if not upload_success:
                    raise Exception("Failed to upload CV to storage")

                # Convert to CloudFront URL for storage in DB
                s3_url = settings.s3_key_to_medialibrary_url(s3_key)
                
                cv_url = s3_url
                cv_filename = form.cv_file.filename
                
            except Exception as e:
                logger.error(f"Error uploading CV file: {str(e)}")
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Error uploading CV file: {str(e)}",
                    data=None
                )
        
        # Create new team member
        new_member = MySiteTeamMember(
            org_id=form.org_id,
            site_id=form.site_id,
            first_name=form.first_name,
            last_name=form.last_name,
            middle_name=form.middle_name,
            title=form.title,
            email=form.email,
            phone=form.phone,
            mobile_phone=form.mobile_phone,
            department=form.department,
            role=form.role,
            job_title=form.job_title,
            is_active=form.is_active if form.is_active is not None else True,
            credentials=form.credentials or [],
            qualifications=form.qualifications or {},
            social_profiles=form.social_profiles or {},
            cv_url=cv_url,
            cv_filename=cv_filename,
            cv_info=form.cv_info or [],
            tags=form.tags or [],
            notes=form.notes,
            external_references=form.external_references or {}
        )
        
        db.add(new_member)
        await db.commit()
        await db.refresh(new_member)
        
        # Prepare response
        response_data = MySiteTeamMemberResponse(
            id=new_member.id,
            site_id=new_member.site_id,
            first_name=new_member.first_name,
            last_name=new_member.last_name,
            middle_name=new_member.middle_name,
            title=new_member.title,
            email=new_member.email,
            phone=new_member.phone,
            mobile_phone=new_member.mobile_phone,
            department=new_member.department,
            role=new_member.role,
            job_title=new_member.job_title,
            is_active=new_member.is_active,
            credentials=new_member.credentials or [],
            qualifications=new_member.qualifications or {},
            social_profiles=new_member.social_profiles or {},
            cv_url=new_member.cv_url,
            cv_filename=new_member.cv_filename,
            cv_info=new_member.cv_info or [],
            tags=new_member.tags or [],
            notes=new_member.notes,
            external_references=new_member.external_references or {},
            full_name=new_member.full_name,
            display_name=new_member.display_name,
            created_at=new_member.created_at.isoformat(),
            updated_at=new_member.updated_at.isoformat()
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Team member added successfully",
            data=response_data.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error adding team member: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding team member: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AddMySiteTeamMemberForm(
        site_id=46941,
        org_id=1,
        user_id=41,
        first_name="John",
        last_name="Doe",
        middle_name="A",
        title="Dr.",
        email="john.doe@example.com",
        phone="+1-555-0100",
        mobile_phone="+1-555-0101",
        department="Oncology",
        role="Principal Investigator",
        job_title="Chief Oncologist",
        credentials=["MD", "PhD"],
        tags=["oncology", "clinical-trials"],
        notes="Experienced in phase III trials"
    )
    
    print("Testing add site team member:")
    result = test_handler(handler, request, stage='dev')
    print(result)
