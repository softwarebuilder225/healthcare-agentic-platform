import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials, MyTrialsTeamMember
from common.utils.utils_user_details import _get_user_details

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetTeamMembersForm(BaseModel):
    """Request model for getting team members from a trial"""
    my_trials_id: Optional[int] = Field(None, description="Trial ID to get team members from")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 123
            }
        }
    }


class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_thumbnail_url: Optional[str] = None


class TeamMemberDetail(BaseModel):
    """Team member details in response"""
    id: int
    user_id: int
    details: UserDetail
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str
    updated_at: str


class GetTeamMembersResponse(BaseModel):
    """Response model for getting team members"""
    my_trials_id: int
    team_members: List[TeamMemberDetail] = Field(default_factory=list, description="Trial team members")
    total_members: int = Field(description="Total number of team members")


async def handler(form: GetTeamMembersForm, db: DBSession):
    try:
        # First, verify the trial exists
        trial_query = select(MyTrials).where(MyTrials.id == form.my_trials_id)
        trial_result = await db.execute(trial_query)
        trial = trial_result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Trial with ID {form.my_trials_id} not found",
                data=None
            )
        
        # Get team members for the trial
        team_members_query = select(MyTrialsTeamMember).where(
            MyTrialsTeamMember.my_trials_id == form.my_trials_id
        ).order_by(MyTrialsTeamMember.created_at)
        
        result = await db.execute(team_members_query)
        team_members = result.scalars().all()
        
        # Get unique user IDs from team members
        user_ids = [member.user_id for member in team_members]

        # Get user details using the utility function
        user_details = await _get_user_details(db, user_ids)

        # Prepare response data with full user details
        team_member_details = []
        for member in team_members:
            user_detail_dict = user_details.get(member.user_id)
            
            if not user_detail_dict:
                continue
            
            team_member_detail = TeamMemberDetail(
                id=member.id,
                user_id=member.user_id,
                details=user_detail_dict,
                role=member.role,
                can_edit=member.can_edit,
                can_manage_team=member.can_manage_team,
                created_at=member.created_at.isoformat(),
                updated_at=member.updated_at.isoformat()
            )
            team_member_details.append(team_member_detail)
        
        response = GetTeamMembersResponse(
            my_trials_id=form.my_trials_id,
            team_members=team_member_details,
            total_members=len(team_member_details)
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(team_member_details)} team members for trial {form.my_trials_id}",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting team members for trial {form.my_trials_id}: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = GetTeamMembersForm(
        my_trials_id=2
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Get team members result:", result)
