import logging
from typing     import List, Dict, Any, Optional
from pydantic   import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies                                     import DBSession
from common.models.api_models                                   import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection  import MySiteTeamMember
from common.sqlalchemy_models.sites.site                        import KitsaSite

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ============================================
# PYDANTIC MODELS
# ============================================

class GetMySiteTeamMemberDetailForm(BaseModel):
    """Request model for getting a specific team member's details"""
    site_id         : int = Field(..., description="Site ID")
    team_member_id  : int = Field(..., description="Team Member ID")
    
    user_id         : Optional[int] = Field(None, description="ID of the user requesting the details")
    org_id          : Optional[int] = Field(None, description="Organization ID")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "site_id": 123,
                "team_member_id": 456,
                "user_id": 789,
                "org_id": 1
            }
        }
    }


class MySiteTeamMemberDetailResponse(BaseModel):
    """Detailed response model for a team member"""
    id: int
    site_id: int
    site_name: Optional[str] = None
    
    # Personal Information
    first_name: str
    last_name: str
    middle_name: Optional[str] = None
    title: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    mobile_phone: Optional[str] = None
    
    # Role and Status
    department: Optional[str] = None
    role: str
    job_title: Optional[str] = None
    is_active: bool
    
    # Qualifications
    credentials: List[str] = []
    qualifications: Dict[str, Any] = {}
    social_profiles: Dict[str, Any] = {}
    
    # CV and Documents
    cv_url: Optional[str] = None
    cv_filename: Optional[str] = None
    cv_info: List[str] = []
    
    # Metadata
    tags: List[str] = []
    notes: Optional[str] = None
    external_references: Dict[str, Any] = {}
    
    # Computed fields
    full_name: str
    display_name: str
    
    # Timestamps
    created_at: str
    updated_at: str


# ============================================
# HANDLER
# ============================================

async def handler(form: GetMySiteTeamMemberDetailForm, db: DBSession = None):
    """Main handler for getting team member details"""
    try:
        # Verify the site exists
        site_query = select(KitsaSite).where(KitsaSite.id == form.site_id)
        
        site_result = await db.execute(site_query)
        site = site_result.scalar_one_or_none()
        
        if not site:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site not found",
                data=None
            )
        
        # Get the team member
        team_member_query = select(MySiteTeamMember).where(
            MySiteTeamMember.id == form.team_member_id,
            MySiteTeamMember.site_id == form.site_id
        )
        
        result = await db.execute(team_member_query)
        team_member = result.scalar_one_or_none()
        
        if not team_member:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Team member not found or does not belong to this site",
                data=None
            )
        
        # Get site name from relationships if available
        site_name = None
        if hasattr(site, 'name_location') and site.name_location:
            site_name = site.name_location[0].name if site.name_location else None
        
        # Prepare detailed response
        response_data = MySiteTeamMemberDetailResponse(
            id=team_member.id,
            site_id=team_member.site_id,
            site_name=site_name,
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
            message="Team member details retrieved successfully",
            data=response_data.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting team member details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting team member details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = GetMySiteTeamMemberDetailForm(
        site_id=2265,
        team_member_id=1,
        user_id=41,
        org_id=1
    )
    
    print("Testing get site team member detail:")
    result = test_handler(handler, request, stage='dev')
    print(result)
