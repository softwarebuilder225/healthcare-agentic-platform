import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrials as MyProtocol, MyTrialsTeamMember as ProtocolTeamMember
)
from common.sqlalchemy_models.user.user import User

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TeamMemberInput(BaseModel):
    """Individual team member input"""
    user_id: int = Field(..., description="User ID to add to the team")
    role: str = Field(..., description="Role name for the team member")
    can_edit: bool = Field(default=False, description="Whether the user can edit the protocol")
    can_manage_team: bool = Field(default=False, description="Whether the user can manage team members")


class UpdateTeamMembersForm(BaseModel):
    """Request model for adding team members to a protocol"""
    protocol_id:    Optional[int] = Field(None, description="Protocol ID to add team members to")
    team_members:   List[TeamMemberInput] = Field(..., description="List of team members to add")
    user_id:        Optional[int] = Field(None, description='USER ID')
    org_id:         Optional[int] = Field(None, description='Active Organization ID')

    model_config = {
        "json_schema_extra": {
            "example": {
                "protocol_id": 123,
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
    updated_at: str

class UpdateTeamMembersResponse(BaseModel):
    """Response model for adding team members"""
    protocol_id: int
    updated_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully updated team members")
    not_found_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that don't exist in the team")
    invalid_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that don't exist in the system")
    total_updated: int = Field(description="Total number of members updated")
    total_not_found: int = Field(description="Total number of members not found in team")
    total_invalid: int = Field(description="Total number of invalid members")


async def handler(form: UpdateTeamMembersForm, db: DBSession):
    try:
        # First, verify the protocol exists
        protocol_query = select(MyProtocol).where(MyProtocol.id == form.protocol_id)
        protocol_result = await db.execute(protocol_query)
        protocol = protocol_result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Protocol with ID {form.protocol_id} not found",
                data=None
            )
        
         # Get all user IDs from the request
        requested_user_ids = [member.user_id for member in form.team_members]
        
        # Verify all users exist in the User table
        users_query = select(User.id).where(User.id.in_(requested_user_ids))
        users_result = await db.execute(users_query)
        valid_user_ids = {user_id for (user_id,) in users_result.fetchall()}

        # Get existing team members to avoid duplicates
        existing_members_query = select(ProtocolTeamMember).where(
            ProtocolTeamMember.protocol_id == form.protocol_id
        )
        existing_result = await db.execute(existing_members_query)
        existing_members = existing_result.scalars().all()
        existing_user_ids = {member.user_id: member for member in existing_members}
        
        updated_members = []
        not_found_members = []
        invalid_members = []
        
        # Process each team member
        for member_input in form.team_members:
             # Check if user exists in User table
            if member_input.user_id not in valid_user_ids:
                invalid_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User does not exist in the system"
                })
                logger.warning(f"User {member_input.user_id} does not exist - cannot update in Protocol {form.protocol_id}")
                continue

            # Check if user is a team member
            if member_input.user_id not in existing_user_ids:
                not_found_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User is not a team member of this Protocol"
                })
                logger.info(f"User {member_input.user_id} is not a team member of Protocol {form.protocol_id}")
                continue

            # Update existing team member
            member = existing_user_ids[member_input.user_id]
            member.role = member_input.role
            member.can_edit = member_input.can_edit
            member.can_manage_team = member_input.can_manage_team

            updated_members.append(member)
            logger.info(f"Updating user {member_input.user_id} with role '{member_input.role}' to protocol {form.protocol_id}")

        # Commit changes if any updates were made
        if updated_members:
            await db.commit()
            # Refresh all updated members to ensure we have latest data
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
            protocol_id=form.protocol_id,
            updated_members=updated_member_details,
            not_found_members=not_found_members,
            invalid_members=invalid_members,
            total_updated=len(updated_members),
            total_not_found=len(not_found_members),
            total_invalid=len(invalid_members)
        )

        message = f"Successfully processed team members for protocol {form.protocol_id}. Updated: {len(updated_members)}, Not Found: {len(not_found_members)}, Invalid: {len(invalid_members)}"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error adding team members to protocol {form.protocol_id}: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = UpdateTeamMembersForm(
        protocol_id=1,
        team_members=[
            {
                "user_id": 1,
                "role": "Admin",
                "can_edit": True,
                "can_manage_team": True
            },
            {
                "user_id": 55,
                "role": "Editor",
                "can_edit": True,
                "can_manage_team": False
            },
            {
                "user_id": 5,
                "role": "Reviewer",
                "can_edit": False,
                "can_manage_team": False
            }
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add team members result:", result)
