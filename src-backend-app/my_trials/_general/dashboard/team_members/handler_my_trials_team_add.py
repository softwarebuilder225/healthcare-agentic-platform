import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from sqlalchemy import select, and_

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials, MyTrialsTeamMember
from common.sqlalchemy_models.user.user import User
from common.sqlalchemy_models.user.org import OrganizationMember
from common.utils.utils_user_details import _get_user_details


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TeamMemberInput(BaseModel):
    """Individual team member input"""
    user_id: int = Field(..., description="User ID to add to the team")
    role: str = Field(..., description="Role name for the team member")
    can_edit: bool = Field(default=False, description="Whether the user can edit the trial")
    can_manage_team: bool = Field(default=False, description="Whether the user can manage team members")


class AddTeamMembersForm(BaseModel):
    """Request model for adding team members to a trial"""
    my_trials_id            : Optional[int] = Field(None, description="Trial ID to add team members to")
    team_members            : List[TeamMemberInput] = Field(..., description="List of team members to add")
    user_id                 : Optional[int] = Field(None, description='USER ID')
    org_id                  : Optional[int] = Field(None, description='Active Organization ID')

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
                    },
                    {
                        "user_id": 101,
                        "role": "admin",
                        "can_edit": True,
                        "can_manage_team": True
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
    details: Dict[str, Optional[str]]


class AddTeamMembersResponse(BaseModel):
    """Response model for adding team members"""
    my_trials_id: int
    added_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully added team members")
    skipped_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that were skipped (already exist)")
    invalid_users: List[Dict[str, Any]] = Field(default_factory=list, description="Users that don't exist in the system")
    total_added: int = Field(description="Total number of members added")
    total_skipped: int = Field(description="Total number of members skipped")
    total_invalid: int = Field(description="Total number of invalid users")


async def handler(form: AddTeamMembersForm, db: DBSession):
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
        
        # Get all existing team members for this trial (used for both authorization and duplicate checking)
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
        
        # Extract existing user IDs for duplicate checking
        existing_user_ids = set(existing_members_map.keys())
        
        # Get all user IDs from the request
        requested_user_ids = [member.user_id for member in form.team_members]
        
        # Verify all users exist in the User table and get their details
        user_details = await _get_user_details(db, requested_user_ids)
        valid_user_ids = set(user_details.keys())
        
        # Verify all users belong to the same organization as the trial
        org_members_query = select(OrganizationMember.user_id).where(
            and_(
                OrganizationMember.org_id == trial.org_id,
                OrganizationMember.user_id.in_(valid_user_ids)
            )
        )
        org_members_result = await db.execute(org_members_query)
        org_user_ids = {user_id for (user_id,) in org_members_result.fetchall()}
        
        added_members = []
        skipped_members = []
        invalid_users = []
        
        # Process each team member
        for member_input in form.team_members:
            # Check if user exists in User table
            if member_input.user_id not in valid_user_ids:
                invalid_users.append({
                    "user_id": member_input.user_id,
                    "reason": "User does not exist in the system"
                })
                logger.warning(f"User {member_input.user_id} does not exist - cannot add to Trial {form.my_trials_id}")
                continue
            
            # Check if user belongs to the trial's organization
            if member_input.user_id not in org_user_ids:
                invalid_users.append({
                    "user_id": member_input.user_id,
                    "reason": f"User does not belong to organization {trial.org_id}"
                })
                logger.warning(f"User {member_input.user_id} does not belong to org {trial.org_id} - cannot add to Trial {form.my_trials_id}")
                continue
            
            # Skip if user is already a team member
            if member_input.user_id in existing_user_ids:
                skipped_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User is already a team member"
                })
                logger.info(f"Skipping user {member_input.user_id} - already a team member of Trial {form.my_trials_id}")
                continue
            
            # Create new team member
            new_member = MyTrialsTeamMember(
                my_trials_id=form.my_trials_id,
                user_id=member_input.user_id,
                role=member_input.role,
                can_edit=member_input.can_edit,
                can_manage_team=member_input.can_manage_team
            )
            
            db.add(new_member)
            added_members.append(new_member)
            logger.info(f"Adding user {member_input.user_id} with role '{member_input.role}' to Trial {form.my_trials_id}")
        
        # Flush to get IDs and timestamps
        if added_members:
            await db.flush()
        
        # Commit all changes
        await db.commit()
        
        # Prepare response data
        added_member_details = [
            TeamMemberDetail(
                user_id=member.user_id,
                role=member.role,
                can_edit=member.can_edit,
                can_manage_team=member.can_manage_team,
                created_at=member.created_at.isoformat(),
                details=user_details[member.user_id]
            )
            for member in added_members
        ]
        
        response = AddTeamMembersResponse(
            my_trials_id=form.my_trials_id,
            added_members=added_member_details,
            skipped_members=skipped_members,
            invalid_users=invalid_users,
            total_added=len(added_members),
            total_skipped=len(skipped_members),
            total_invalid=len(invalid_users)
        )

        message = f"Successfully processed team members for Trial {form.my_trials_id}. Added: {len(added_members)}, Skipped: {len(skipped_members)}, Invalid: {len(invalid_users)}"

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error adding team members to Trial {form.my_trials_id}: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = AddTeamMembersForm(
        my_trials_id=2,
        team_members=[
            {
                "user_id": 1,
                "role": "Admin",
                "can_edit": True,
                "can_manage_team": True
            },
            {
                "user_id": 41,
                "role": "Editor",
                "can_edit": True,
                "can_manage_team": False
            }
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add team members result:", result)
