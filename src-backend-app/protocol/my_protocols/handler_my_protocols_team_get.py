import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from datetime import date

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol, ProtocolTeamMember
from common.utils.utils_user_details import _get_user_details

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


class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_original_url: Optional[str] = None
    profile_photo_thumbnail_url: Optional[str] = None
    profile_photo_medium_url: Optional[str] = None
    date_of_birth: Optional[date] = None
    company_name: Optional[str] = None
    phone_primary: Optional[str] = None
    address_line1: Optional[str] = None
    address_line2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    postal_code: Optional[str] = None
    country: Optional[str] = None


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
        
        # Get unique user IDs from team members
        user_ids = [member.user_id for member in team_members]

        # Get user details using the utility function
        user_details = await _get_user_details(db, user_ids)

        # Prepare response data with full user details
        team_member_details = []
        for member in team_members:
            user_detail_dict = user_details.get(member.user_id)
            
            if not user_detail_dict:
                logger.warning(f"User {member.user_id} not found for team member {member.id}")
                continue
            
            team_member_details.append(
                TeamMemberDetail(
                    id=member.id,
                    user_id=member.user_id,
                    details=user_detail_dict,
                    role=member.role,
                    can_edit=member.can_edit,
                    can_manage_team=member.can_manage_team,
                    created_at=member.created_at.isoformat(),
                    updated_at=member.updated_at.isoformat()
                )
            )
        
        response = GetTeamMembersResponse(
            protocol_id=form.protocol_id,
            team_members=team_member_details,
            total_members=len(team_member_details)
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(team_member_details)} team members for protocol {form.protocol_id}",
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
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = GetTeamMembersForm(
        protocol_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Get team members result:", result)