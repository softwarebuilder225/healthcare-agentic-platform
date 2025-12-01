import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, and_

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
    user_id: int = Field(..., description="User ID of the team member to update")
    role: Optional[str] = Field(None, description="Role name for the team member (only updates if provided)")
    can_edit: Optional[bool] = Field(None, description="Whether the user can edit the trial (only updates if provided)")
    can_manage_team: Optional[bool] = Field(None, description="Whether the user can manage team members (only updates if provided)")


class UpdateTeamMembersForm(BaseModel):
    """Request model for updating team members for a trial. This will only update roles and permissions for existing members."""
    my_trials_id:   Optional[int] = Field(None, description="Trial ID to update team members for")
    team_members:   List[TeamMemberInput] = Field(..., description="List of team members to update with new roles/permissions")
    user_id:        Optional[int] = Field(None, description='USER ID')
    org_id:         Optional[int] = Field(None, description='Active Organization ID')

    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 123,
                "team_members": [
                    {
                        "user_id": 456,
                        "role": "senior_reviewer",
                        "can_edit": True,
                        "can_manage_team": True
                    },
                    {
                        "user_id": 789,
                        "role": "lead_contributor"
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


class DeletedMemberDetail(BaseModel):
    """Details of a member that was not found"""
    user_id: int
    reason: str


class UpdateTeamMembersResponse(BaseModel):
    """Response model for updating team members"""
    my_trials_id: int
    updated_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully updated team members")
    not_found_members: List[DeletedMemberDetail] = Field(default_factory=list, description="Members that are not in the team")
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
        
        # Get requested user IDs from the form
        requested_user_ids = {member.user_id for member in form.team_members}
        
        # Verify all requested users exist in the system
        users_query = select(User.id).where(User.id.in_(requested_user_ids))
        users_result = await db.execute(users_query)
        valid_user_ids = {user_id for (user_id,) in users_result.fetchall()}
        
        # Track invalid users
        invalid_members = []
        for member_input in form.team_members:
            if member_input.user_id not in valid_user_ids:
                invalid_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User does not exist in the system"
                })
                logger.warning(f"User {member_input.user_id} does not exist - cannot update for Trial {form.my_trials_id}")
        
        # Filter out invalid users from requested list
        valid_requested_user_ids = requested_user_ids & valid_user_ids
        
        # Get all existing team members for this trial that match the requested user IDs
        existing_members_query = select(MyTrialsTeamMember).where(
            MyTrialsTeamMember.my_trials_id == form.my_trials_id,
            MyTrialsTeamMember.user_id.in_(valid_requested_user_ids)
        )
        existing_result = await db.execute(existing_members_query)
        existing_members = existing_result.scalars().all()
        existing_members_map = {member.user_id: member for member in existing_members}
        existing_user_ids = set(existing_members_map.keys())
        
        updated_members = []
        not_found_members = []
        
        # Create a map of requested members for easy lookup
        requested_members_map = {member.user_id: member for member in form.team_members if member.user_id in valid_user_ids}
        
        # Update existing members only
        for user_id in valid_requested_user_ids:
            member_input = requested_members_map[user_id]
            
            # Check if user is in the team
            if user_id not in existing_user_ids:
                not_found_members.append(
                    DeletedMemberDetail(
                        user_id=user_id,
                        reason="User is not a member of this trial team"
                    )
                )
                logger.warning(f"User {user_id} is not a team member of trial {form.my_trials_id} - cannot update")
                continue
            
            existing_member = existing_members_map[user_id]
            
            # Only update fields that are provided (not None)
            if member_input.role is not None:
                existing_member.role = member_input.role
            if member_input.can_edit is not None:
                existing_member.can_edit = member_input.can_edit
            if member_input.can_manage_team is not None:
                existing_member.can_manage_team = member_input.can_manage_team
            
            updated_members.append(existing_member)
            logger.info(f"Updating user {user_id} for trial {form.my_trials_id}")
        
        # Commit all changes
        await db.commit()
        
        # Refresh all members to get updated timestamps
        for member in updated_members:
            await db.refresh(member)
        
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
        
        message = f"Successfully processed team members for trial {form.my_trials_id}. Updated: {len(updated_members)}, Not found: {len(not_found_members)}, Invalid: {len(invalid_members)}"
        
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
                "role": "Senior Admin",
                "can_edit": True,
                "can_manage_team": True
            },
            {
                "user_id": 2,
                "role": "Reviewer"
                # Only updating role, permissions remain unchanged
            }
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update team members result:", result)
