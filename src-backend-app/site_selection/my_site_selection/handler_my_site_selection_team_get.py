import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_selection.my_site_selection import MySiteSelection, SiteSelectionTeamMember


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetTeamMembersForm(BaseModel):
    """Request model for getting team members from a site selection"""
    site_selection_id: Optional[int] = Field(None, description="Site Selection ID to get team members from")

    model_config = {
        "json_schema_extra": {
            "example": {
                "site_selection_id": 123
            }
        }
    }


class TeamMemberDetail(BaseModel):
    """Team member details in response"""
    id: int
    user_id: int
    user_email: Optional[str] = Field(default=None, description="User email (to be populated later)")
    user_name: Optional[str] = Field(default=None, description="User name (to be populated later)")
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str
    updated_at: str


class GetTeamMembersResponse(BaseModel):
    """Response model for getting team members"""
    site_selection_id: int
    team_members: List[TeamMemberDetail] = Field(default_factory=list, description="Site Selection team members")
    total_members: int = Field(description="Total number of team members")


async def handler(form: GetTeamMembersForm, db: DBSession):
    try:
        # First, verify the site selection exists
        site_selection_query = select(MySiteSelection).where(MySiteSelection.id == form.site_selection_id)
        site_selection_result = await db.execute(site_selection_query)
        site_selection = site_selection_result.scalar_one_or_none()

        if not site_selection:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Site Selection with ID {form.site_selection_id} not found",
                data=None
            )
        
        # Get team members for the site selection 
        team_members_query = select(SiteSelectionTeamMember).where(
            SiteSelectionTeamMember.site_selection_id == form.site_selection_id
        ).order_by(SiteSelectionTeamMember.created_at)

        result = await db.execute(team_members_query)
        team_members = result.scalars().all()
        
        # Prepare response data
        team_member_details = [
            TeamMemberDetail(
                id=member.id,
                user_id=member.user_id,
                user_email=None,  # To be populated later when user data is available
                user_name=None,   # To be populated later when user data is available
                role=member.role,
                can_edit=member.can_edit,
                can_manage_team=member.can_manage_team,
                created_at=member.created_at.isoformat(),
                updated_at=member.updated_at.isoformat()
            )
            for member in team_members
        ]
        
        response = GetTeamMembersResponse(
            site_selection_id=form.site_selection_id,
            team_members=team_member_details,
            total_members=len(team_members)
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(team_members)} team members for site selection {form.site_selection_id}",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting team members for site selection {form.site_selection_id}: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = GetTeamMembersForm(
        site_selection_id=2
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Get team members result:", result)