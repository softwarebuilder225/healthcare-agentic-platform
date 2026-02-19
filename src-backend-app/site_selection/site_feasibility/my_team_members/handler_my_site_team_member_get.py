import logging
from typing     import List, Dict, Any, Optional
from pydantic   import BaseModel, Field
from sqlalchemy import select, or_, func, and_

from common.db.dependencies                                     import DBSession
from common.models.api_models                                   import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination                                    import get_pagination_dict
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection  import MySiteTeamMember
from common.sqlalchemy_models.sites.site                        import KitsaSite

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ============================================
# PYDANTIC MODELS
# ============================================

class MySiteTeamMemberResponse(BaseModel):
    """Response model for a single team member"""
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


class GetMySiteTeamMembersForm(BaseModel):
    """Request model for getting team members for a site"""
    site_id: int = Field(..., description="Site ID")
    
    user_id: Optional[int] = Field(None, description="ID of the user requesting the team members")
    org_id: Optional[int] = Field(None, description="Organization ID")
    
    # Optional filters
    role: Optional[List[str]] = Field(None, description="List of roles to filter by")
    department: Optional[List[str]] = Field(None, description="List of departments to filter by")
    is_active: Optional[bool] = Field(None, description="Filter by active status")
    tags: Optional[List[str]] = Field(None, description="List of tags to filter by")
    search_name: Optional[str] = Field(None, description="Search by name (first, last, or middle)")
    search_email: Optional[str] = Field(None, description="Search by email")
    credentials: Optional[List[str]] = Field(None, description="Filter by credentials")
    
    pagination: PaginationRequest = Field(default_factory=PaginationRequest, description="Pagination parameters")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "site_id": 123,
                "user_id": 456,
                "org_id": 789,
                "role": ["Principal Investigator", "Research Coordinator"],
                "department": ["Oncology"],
                "is_active": True,
                "tags": ["clinical-trials"],
                "search_name": "John"
            }
        }
    }


class GetMySiteTeamMembersResponse(BaseModel):
    """Response model for getting team members"""
    site_id: int
    site_name: Optional[str] = None
    team_members: List[MySiteTeamMemberResponse] = Field(default_factory=list)
    pagination: Dict[str, Any] = Field(default_factory=dict)


# ============================================
# HANDLER
# ============================================

async def handler(form: GetMySiteTeamMembersForm, db: DBSession = None):
    """Main handler for getting site team members"""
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
        
        # Build query for team members
        team_members_query = select(MySiteTeamMember).where(
            MySiteTeamMember.site_id == form.site_id
        )
        
        # Apply filters
        filters = []
        
        # Role filter
        if form.role:
            filters.append(MySiteTeamMember.role.in_(form.role))
        
        # Department filter
        if form.department:
            filters.append(MySiteTeamMember.department.in_(form.department))
        
        # Active status filter
        if form.is_active is not None:
            filters.append(MySiteTeamMember.is_active == form.is_active)
        
        # Tags filter
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                tag_conditions.append(
                    func.array_to_string(MySiteTeamMember.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))
        
        # Name search filter
        if form.search_name:
            name_conditions = [
                MySiteTeamMember.first_name.ilike(f"%{form.search_name}%"),
                MySiteTeamMember.last_name.ilike(f"%{form.search_name}%"),
                MySiteTeamMember.middle_name.ilike(f"%{form.search_name}%")
            ]
            filters.append(or_(*name_conditions))
        
        # Email search filter
        if form.search_email:
            filters.append(MySiteTeamMember.email.ilike(f"%{form.search_email}%"))
        
        # Credentials filter
        if form.credentials:
            cred_conditions = []
            for cred in form.credentials:
                cred_conditions.append(
                    func.array_to_string(MySiteTeamMember.credentials, ',').ilike(f'%{cred}%')
                )
            if cred_conditions:
                filters.append(or_(*cred_conditions))
        
        # Apply all filters
        if filters:
            team_members_query = team_members_query.where(and_(*filters))
        
        # Get total count before pagination
        count_query = select(func.count()).select_from(team_members_query.subquery())
        count_result = await db.execute(count_query)
        total_count = count_result.scalar()
        
        # Apply sorting
        sort_column = getattr(MySiteTeamMember, form.pagination.sort_by, MySiteTeamMember.created_at)
        if form.pagination.sort_dir.lower() == "desc":
            team_members_query = team_members_query.order_by(sort_column.desc())
        else:
            team_members_query = team_members_query.order_by(sort_column.asc())
        
        # Apply pagination
        offset = form.pagination.page * form.pagination.limit
        team_members_query = team_members_query.offset(offset).limit(form.pagination.limit)
        
        # Execute query
        result = await db.execute(team_members_query)
        team_members = result.scalars().all()
        
        # Prepare response data
        team_member_responses = []
        for member in team_members:
            team_member_responses.append(
                MySiteTeamMemberResponse(
                    id=member.id,
                    site_id=member.site_id,
                    first_name=member.first_name,
                    last_name=member.last_name,
                    middle_name=member.middle_name,
                    title=member.title,
                    email=member.email,
                    phone=member.phone,
                    mobile_phone=member.mobile_phone,
                    department=member.department,
                    role=member.role,
                    job_title=member.job_title,
                    is_active=member.is_active,
                    credentials=member.credentials or [],
                    qualifications=member.qualifications or {},
                    social_profiles=member.social_profiles or {},
                    cv_url=member.cv_url,
                    cv_filename=member.cv_filename,
                    cv_info=member.cv_info or [],
                    tags=member.tags or [],
                    notes=member.notes,
                    external_references=member.external_references or {},
                    full_name=member.full_name,
                    display_name=member.display_name,
                    created_at=member.created_at.isoformat(),
                    updated_at=member.updated_at.isoformat()
                )
            )
        
        # Get site name from relationships if available
        site_name = None
        if hasattr(site, 'name_location') and site.name_location:
            site_name = site.name_location[0].name if site.name_location else None
        
        # Prepare pagination info
        pagination_info = get_pagination_dict(
            total_count=total_count,
            page=form.pagination.page,
            limit=form.pagination.limit
        )
        
        # Add sort information to pagination
        pagination_info['sort_by'] = form.pagination.sort_by
        pagination_info['sort_dir'] = form.pagination.sort_dir
        
        response_data = GetMySiteTeamMembersResponse(
            site_id=form.site_id,
            site_name=site_name,
            team_members=team_member_responses,
            pagination=pagination_info
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(team_member_responses)} team members",
            data=response_data.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting team members: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = GetMySiteTeamMembersForm(
        site_id=2265,
        user_id=41,
        org_id=1,
        role=["Principal Investigator"],
        is_active=True,
        pagination=PaginationRequest(
            page=0,
            limit=25,
            sort_by="created_at",
            sort_dir="desc"
        )
    )
    
    print("Testing get site team members:")
    result = test_handler(handler, request, stage='dev')
    print(result)
