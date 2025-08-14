import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from sqlalchemy import select, and_

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import (
    MyProtocol, ProtocolTeamMember
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TeamMemberInput(BaseModel):
    """Individual team member input"""
    user_id: int = Field(..., description="User ID to add to the team")
    role: str = Field(..., description="Role name for the team member")
    can_edit: bool = Field(default=False, description="Whether the user can edit the protocol")
    can_manage_team: bool = Field(default=False, description="Whether the user can manage team members")


class AddTeamMembersForm(BaseModel):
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


class AddTeamMembersResponse(BaseModel):
    """Response model for adding team members"""
    protocol_id: int
    added_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully added team members")
    skipped_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that were skipped (already exist)")
    total_added: int = Field(description="Total number of members added")
    total_skipped: int = Field(description="Total number of members skipped")


async def handler(form: AddTeamMembersForm, db: DBSession):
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
        
        # Get existing team members to avoid duplicates
        existing_members_query = select(ProtocolTeamMember).where(
            ProtocolTeamMember.protocol_id == form.protocol_id
        )
        existing_result = await db.execute(existing_members_query)
        existing_members = existing_result.scalars().all()
        existing_user_ids = {member.user_id for member in existing_members}
        
        added_members = []
        skipped_members = []
        
        # Process each team member
        for member_input in form.team_members:
            # Skip if user is already a team member
            if member_input.user_id in existing_user_ids:
                skipped_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User is already a team member"
                })
                logger.info(f"Skipping user {member_input.user_id} - already a team member of protocol {form.protocol_id}")
                continue
            
            # Create new team member
            new_member = ProtocolTeamMember(
                protocol_id=form.protocol_id,
                user_id=member_input.user_id,
                role=member_input.role,
                can_edit=member_input.can_edit,
                can_manage_team=member_input.can_manage_team
            )
            
            db.add(new_member)
            added_members.append(new_member)
            logger.info(f"Adding user {member_input.user_id} with role '{member_input.role}' to protocol {form.protocol_id}")
        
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
                created_at=member.created_at.isoformat()
            )
            for member in added_members
        ]
        
        response = AddTeamMembersResponse(
            protocol_id=form.protocol_id,
            added_members=added_member_details,
            skipped_members=skipped_members,
            total_added=len(added_members),
            total_skipped=len(skipped_members)
        )
        
        message = f"Successfully processed team members for protocol {form.protocol_id}. Added: {len(added_members)}, Skipped: {len(skipped_members)}"
        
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
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = AddTeamMembersForm(
        protocol_id=2,
        team_members=[
            {
                "user_id": 10,
                "role": "reviewer",
                "can_edit": True,
                "can_manage_team": False
            },
            {
                "user_id": 11,
                "role": "contributor",
                "can_edit": True,
                "can_manage_team": False
            },
            {
                "user_id": 12,
                "role": "observer",
                "can_edit": False,
                "can_manage_team": False
            }
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add team members result:", result)