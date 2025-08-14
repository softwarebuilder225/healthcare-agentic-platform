import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import (
    MyProtocol, ProtocolTeamMember
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetTeamMembersForm(BaseModel):
    """Request model for getting team members from a protocol"""
    protocol_id: Optional[int] = Field(None, description="Protocol ID to get team members from")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "protocol_id": 123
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
    protocol_id: int
    team_members: List[TeamMemberDetail] = Field(default_factory=list, description="Protocol team members")
    total_members: int = Field(description="Total number of team members")


async def handler(form: GetTeamMembersForm, db: DBSession):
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
        
        # Get team members for the protocol
        team_members_query = select(ProtocolTeamMember).where(
            ProtocolTeamMember.protocol_id == form.protocol_id
        ).order_by(ProtocolTeamMember.created_at)
        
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
            protocol_id=form.protocol_id,
            team_members=team_member_details,
            total_members=len(team_members)
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(team_members)} team members for protocol {form.protocol_id}",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting team members for protocol {form.protocol_id}: {str(e)}")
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
        protocol_id=2
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Get team members result:", result)