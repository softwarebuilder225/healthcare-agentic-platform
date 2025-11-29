import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrials, MyTrialsTeamMember
)
from common.sqlalchemy_models.user.user import User

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TeamMemberInput(BaseModel):
    """Individual team member input"""
    user_id: int = Field(..., description="User ID to add to the team")
    role: str = Field(..., description="Role name for the team member")
    can_edit: bool = Field(default=False, description="Whether the user can edit the trial")
    can_manage_team: bool = Field(default=False, description="Whether the user can manage team members")


class UpdateTeamMembersForm(BaseModel):
    """Request model for updating team members to a trial"""
    my_trials_id:   Optional[int] = Field(None, description="Trial ID to update team members to")
    team_members:   List[TeamMemberInput] = Field(..., description="List of team members to update")
    user_id:        Optional[int] = Field(None, description='USER ID')
    org_id:         Optional[int] = Field(None, description='Active Organization ID')

    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 123,
                "team_members": [
                    {
                        "user_id": 456,
                        "role": "reviewer",
                        "can_edit": True,
                        "can_manage_team": False
                    },
                    {
                        "user_id": 789,
                        "role": "contributor",
                        "can_edit": True,
                        "can_manage_team": False
                    }
                ]
            }
        }
    }


class TeamMemberDetail(BaseModel):
    """Team member details in response"""
    user_id: int
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str
    updated_at: str


class UpdateTeamMembersResponse(BaseModel):
    """Response model for updating team members"""
    my_trials_id: int
    updated_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully updated team members")
    not_found_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that don't exist in the team")
    invalid_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that don't exist in the system")
    total_updated: int = Field(description="Total number of members updated")
    total_not_found: int = Field(description="Total number of members not found in team")
    total_invalid: int = Field(description="Total number of invalid members")


async def handler(form: UpdateTeamMembersForm, db: DBSession):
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
        
        updated_members = []
        not_found_members = []
        invalid_members = []
        
        # Process each team member
        for member_input in form.team_members:
            # Check if user exists in system
            user_query = select(User).where(User.id == member_input.user_id)
            user_result = await db.execute(user_query)
            user = user_result.scalar_one_or_none()
            
            if not user:
                invalid_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User does not exist in the system"
                })
                continue
            
            # Get existing team member
            member_query = select(MyTrialsTeamMember).where(
                MyTrialsTeamMember.my_trials_id == form.my_trials_id,
                MyTrialsTeamMember.user_id == member_input.user_id
            )
            member_result = await db.execute(member_query)
            existing_member = member_result.scalar_one_or_none()
            
            if not existing_member:
                not_found_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User is not a team member"
                })
                continue
            
            # Update the member
            existing_member.role = member_input.role
            existing_member.can_edit = member_input.can_edit
            existing_member.can_manage_team = member_input.can_manage_team
            
            updated_members.append(existing_member)
        
        # Commit all changes
        await db.commit()
        
        # Prepare response data
        updated_member_details = [
            TeamMemberDetail(
                user_id=member.user_id,
                role=member.role,
                can_edit=member.can_edit,
                can_manage_team=member.can_manage_team,
                created_at=member.created_at.isoformat(),
                updated_at=member.updated_at.isoformat()
            )
            for member in updated_members
        ]
        
        response = UpdateTeamMembersResponse(
            my_trials_id=form.my_trials_id,
            updated_members=updated_member_details,
            not_found_members=not_found_members,
            invalid_members=invalid_members,
            total_updated=len(updated_members),
            total_not_found=len(not_found_members),
            total_invalid=len(invalid_members)
        )
        
        message = f"Successfully processed team member updates for trial {form.my_trials_id}. Updated: {len(updated_members)}, Not found: {len(not_found_members)}, Invalid: {len(invalid_members)}"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error updating team members for trial {form.my_trials_id}: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = UpdateTeamMembersForm(
        my_trials_id=2,
        team_members=[
            {
                "user_id": 1,
                "role": "Admin",
                "can_edit": True,
                "can_manage_team": True
            }
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update team members result:", result)
