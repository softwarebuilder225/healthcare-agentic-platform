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
    """Request model for updating team members for a trial. This will add new members, update existing ones, and remove any not in the list."""
    my_trials_id:   Optional[int] = Field(None, description="Trial ID to update team members for")
    team_members:   List[TeamMemberInput] = Field(..., description="Complete list of team members - will add new, update existing, and remove others")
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


class DeletedMemberDetail(BaseModel):
    """Details of a deleted team member"""
    user_id: int
    role: str


class UpdateTeamMembersResponse(BaseModel):
    """Response model for updating team members"""
    my_trials_id: int
    added_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully added team members")
    updated_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully updated team members")
    deleted_members: List[DeletedMemberDetail] = Field(default_factory=list, description="Successfully deleted team members")
    invalid_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that don't exist in the system")
    total_added: int = Field(description="Total number of members added")
    total_updated: int = Field(description="Total number of members updated")
    total_deleted: int = Field(description="Total number of members deleted")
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
        
        # Get all existing team members for this trial (used for both authorization and update logic)
        existing_members_query = select(MyTrialsTeamMember).where(
            MyTrialsTeamMember.my_trials_id == form.my_trials_id
        )
        existing_result = await db.execute(existing_members_query)
        existing_members = existing_result.scalars().all()
        existing_members_map = {member.user_id: member for member in existing_members}
        
        # Authorization check: Verify the current user has permission to manage team members
        user_team_member = existing_members_map.get(form.user_id)
        
        if not user_team_member or not user_team_member.can_manage_team:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="You do not have permission to manage team members for this trial",
                data=None
            )
        
        # Extract existing user IDs
        existing_user_ids = set(existing_members_map.keys())
        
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
                logger.warning(f"User {member_input.user_id} does not exist - cannot add/update for Trial {form.my_trials_id}")
        
        # Filter out invalid users from requested list
        valid_requested_user_ids = requested_user_ids & valid_user_ids
        
        added_members = []
        updated_members = []
        deleted_members = []
        
        # Determine who to add, update, and delete
        users_to_add = valid_requested_user_ids - existing_user_ids
        users_to_update = valid_requested_user_ids & existing_user_ids
        users_to_delete = existing_user_ids - valid_requested_user_ids
        
        # Create a map of requested members for easy lookup
        requested_members_map = {member.user_id: member for member in form.team_members if member.user_id in valid_user_ids}
        
        # Add new members
        for user_id in users_to_add:
            member_input = requested_members_map[user_id]
            new_member = MyTrialsTeamMember(
                my_trials_id=form.my_trials_id,
                user_id=user_id,
                role=member_input.role,
                can_edit=member_input.can_edit,
                can_manage_team=member_input.can_manage_team
            )
            db.add(new_member)
            added_members.append(new_member)
            logger.info(f"Adding user {user_id} with role '{member_input.role}' to trial {form.my_trials_id}")
        
        # Update existing members
        for user_id in users_to_update:
            member_input = requested_members_map[user_id]
            existing_member = existing_members_map[user_id]
            
            existing_member.role = member_input.role
            existing_member.can_edit = member_input.can_edit
            existing_member.can_manage_team = member_input.can_manage_team
            
            updated_members.append(existing_member)
            logger.info(f"Updating user {user_id} with role '{member_input.role}' for trial {form.my_trials_id}")
        
        # Delete members not in the new list
        for user_id in users_to_delete:
            existing_member = existing_members_map[user_id]
            deleted_members.append(
                DeletedMemberDetail(
                    user_id=existing_member.user_id,
                    role=existing_member.role
                )
            )
            await db.delete(existing_member)
            logger.info(f"Deleting user {user_id} from trial {form.my_trials_id}")
        
        # Flush to get IDs and timestamps for added members
        if added_members:
            await db.flush()
        
        # Commit all changes
        await db.commit()
        
        # Refresh all members to get updated timestamps
        for member in updated_members:
            await db.refresh(member)
        
        # Prepare response data
        added_member_details = [
            TeamMemberDetail(
                user_id=member.user_id,
                role=member.role,
                can_edit=member.can_edit,
                can_manage_team=member.can_manage_team,
                created_at=member.created_at.isoformat(),
                updated_at=member.updated_at.isoformat()
            )
            for member in added_members
        ]
        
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
            added_members=added_member_details,
            updated_members=updated_member_details,
            deleted_members=deleted_members,
            invalid_members=invalid_members,
            total_added=len(added_members),
            total_updated=len(updated_members),
            total_deleted=len(deleted_members),
            total_invalid=len(invalid_members)
        )
        
        message = f"Successfully processed team members for trial {form.my_trials_id}. Added: {len(added_members)}, Updated: {len(updated_members)}, Deleted: {len(deleted_members)}, Invalid: {len(invalid_members)}"
        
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
