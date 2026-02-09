import logging
from typing     import List, Dict, Any, Optional
from pydantic   import BaseModel, Field, EmailStr
from sqlalchemy import select
from fastapi    import UploadFile

from common.db.dependencies                                     import DBSession
from common.models.api_models                                   import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection  import MySiteTeamMember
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

class EditMySiteTeamMemberForm(BaseModel):
    """Request model for editing a team member (comprehensive updates)"""
    site_id: int
    team_member_id: int
    
    user_id: Optional[int] = None
    org_id: Optional[int] = None
    
    # Personal Information (all optional for editing)
    first_name: Optional[str] = Field(None, description="First name of team member")
    last_name: Optional[str] = Field(None, description="Last name of team member")
    middle_name: Optional[str] = Field(None, description="Middle name")
    title: Optional[str] = Field(None, description="Title (Dr., Prof., etc.)")
    email: Optional[EmailStr] = Field(None, description="Email address")
    phone: Optional[str] = Field(None, description="Phone number")
    mobile_phone: Optional[str] = Field(None, description="Mobile phone number")
    
    # Role and Status
    department: Optional[str] = Field(None, description="Department")
    role: Optional[str] = Field(None, description="Role at the site")
    job_title: Optional[str] = Field(None, description="Job title")
    is_active: Optional[bool] = Field(None, description="Is the team member active")
    
    # Qualifications
    credentials: Optional[List[str]] = Field(None, description="Credentials (MD, PhD, RN, etc.)")
    qualifications: Optional[Dict[str, Any]] = Field(None, description="Additional qualifications")
    social_profiles: Optional[Dict[str, Any]] = Field(None, description="Social media profiles")
    
    # CV Information
    cv_info: Optional[List[str]] = Field(None, description="CV information")
    
    # Metadata
    tags: Optional[List[str]] = Field(None, description="Tags for categorization")
    notes: Optional[str] = Field(None, description="Additional notes")
    external_references: Optional[Dict[str, Any]] = Field(None, description="External references")
    
    # CV file upload (handled separately)
    cv_file: Optional[UploadFile] = None
    delete_cv: Optional[bool] = Field(False, description="Delete existing CV document")
    
    model_config = {
        "arbitrary_types_allowed": True,
        "json_schema_extra": {
            "example": {
                "site_id": 123,
                "team_member_id": 456,
                "first_name": "John",
                "last_name": "Doe",
                "email": "john.doe@example.com",
                "role": "Principal Investigator",
                "is_active": True,
                "credentials": ["MD", "PhD"],
                "tags": ["oncology", "clinical-trials"]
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
    form: Optional[EditMySiteTeamMemberForm], 
    db: DBSession,
    error: Optional[str] = None
):
    """Main handler for editing site team members"""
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
        
        # Find the team member
        team_member_query = select(MySiteTeamMember).where(
            MySiteTeamMember.id == form.team_member_id,
            MySiteTeamMember.site_id == form.site_id
        )
        
        if form.org_id:
            team_member_query = team_member_query.where(
                MySiteTeamMember.org_id == form.org_id
            )
        
        result = await db.execute(team_member_query)
        team_member = result.scalar_one_or_none()
        
        if not team_member:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Team member not found or does not belong to this site",
                data=None
            )
        
        # Track what was updated
        updated_fields = []
        
        # Update personal information
        if form.first_name is not None:
            team_member.first_name = form.first_name
            updated_fields.append("first_name")
        
        if form.last_name is not None:
            team_member.last_name = form.last_name
            updated_fields.append("last_name")
        
        if form.middle_name is not None:
            team_member.middle_name = form.middle_name
            updated_fields.append("middle_name")
        
        if form.title is not None:
            team_member.title = form.title
            updated_fields.append("title")
        
        if form.email is not None:
            team_member.email = form.email
            updated_fields.append("email")
        
        if form.phone is not None:
            team_member.phone = form.phone
            updated_fields.append("phone")
        
        if form.mobile_phone is not None:
            team_member.mobile_phone = form.mobile_phone
            updated_fields.append("mobile_phone")
        
        # Update role and status
        if form.department is not None:
            team_member.department = form.department
            updated_fields.append("department")
        
        if form.role is not None:
            team_member.role = form.role
            updated_fields.append("role")
        
        if form.job_title is not None:
            team_member.job_title = form.job_title
            updated_fields.append("job_title")
        
        if form.is_active is not None:
            team_member.is_active = form.is_active
            updated_fields.append("is_active")
        
        # Update qualifications
        if form.credentials is not None:
            team_member.credentials = form.credentials
            updated_fields.append("credentials")
        
        if form.qualifications is not None:
            team_member.qualifications = form.qualifications
            updated_fields.append("qualifications")
        
        if form.social_profiles is not None:
            team_member.social_profiles = form.social_profiles
            updated_fields.append("social_profiles")
        
        # Update CV info
        if form.cv_info is not None:
            team_member.cv_info = form.cv_info
            updated_fields.append("cv_info")
        
        # Update metadata
        if form.tags is not None:
            team_member.tags = list(set(form.tags))
            updated_fields.append("tags")
        
        if form.notes is not None:
            team_member.notes = form.notes
            updated_fields.append("notes")
        
        if form.external_references is not None:
            team_member.external_references = form.external_references
            updated_fields.append("external_references")
        
        # Handle CV file deletion
        if form.delete_cv and team_member.cv_url:
            # Simply clear the CV fields without deleting from S3
            team_member.cv_url = None
            team_member.cv_filename = None
            updated_fields.append("cv_deleted")
        
        # Handle CV file upload
        if form.cv_file:
            try:
                # Validate the file
                validate_document_file(form.cv_file)
                
                # Clear old CV reference if exists (new CV will replace it)
                if team_member.cv_url:
                    logger.info(f"Replacing existing CV: {team_member.cv_url}")
                
                # Read file bytes
                file_bytes = await form.cv_file.read()
                
                # Generate S3 key for new CV (org-scoped path)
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

                team_member.cv_url = s3_url
                team_member.cv_filename = form.cv_file.filename
                updated_fields.append("cv_uploaded")
                
            except Exception as e:
                logger.error(f"Error uploading CV file: {str(e)}")
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Error uploading CV file: {str(e)}",
                    data=None
                )
        
        # Check if anything was updated
        if not updated_fields:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No fields to update provided",
                data=None
            )
        
        # Commit changes
        await db.commit()
        await db.refresh(team_member)
        
        # Prepare response
        response_data = MySiteTeamMemberResponse(
            id=team_member.id,
            site_id=team_member.site_id,
            first_name=team_member.first_name,
            last_name=team_member.last_name,
            middle_name=team_member.middle_name,
            title=team_member.title,
            email=team_member.email,
            phone=team_member.phone,
            mobile_phone=team_member.mobile_phone,
            department=team_member.department,
            role=team_member.role,
            job_title=team_member.job_title,
            is_active=team_member.is_active,
            credentials=team_member.credentials or [],
            qualifications=team_member.qualifications or {},
            social_profiles=team_member.social_profiles or {},
            cv_url=team_member.cv_url,
            cv_filename=team_member.cv_filename,
            cv_info=team_member.cv_info or [],
            tags=team_member.tags or [],
            notes=team_member.notes,
            external_references=team_member.external_references or {},
            full_name=team_member.full_name,
            display_name=team_member.display_name,
            created_at=team_member.created_at.isoformat(),
            updated_at=team_member.updated_at.isoformat()
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Team member updated successfully. Updated fields: {', '.join(updated_fields)}",
            data=response_data.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error editing team member: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error editing team member: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = EditMySiteTeamMemberForm(
        site_id=2265,
        team_member_id=2,
        org_id=1,
        user_id=41,
        first_name="Jane",
        email="jane.doe@example.com",
        phone="+1-555-0200",
        department="Cardiology",
        is_active=True,
        credentials=["MD", "PhD", "FACC"],
        tags=["cardiology", "clinical-trials", "expert"]
    )
    
    print("Testing edit site team member:")
    result = test_handler(handler, request, stage='dev')
    print(result)
