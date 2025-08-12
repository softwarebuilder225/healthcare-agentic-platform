import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from sqlalchemy import select, delete
from streamlit import form

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import (
    MyProtocol, ProtocolTeamMember
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TeamMemberForm(BaseModel):
    """Individual team member to add"""
    user_id         : int = Field(..., description="User ID to add to the protocol team")
    role            : str = Field(..., description="Role for the team member (ex: admin, editor, viewer)")
    can_edit        : bool = Field(..., description="Whether the member can edit")
    can_manage_team : bool = Field(..., description="Whether the member can manage the team")


class ManageTeamMembersForm(BaseModel):
    """Request model for updating team members for a protocol
    """
    org_id: int = Field(..., description="Organization ID")
    protocol_id: int = Field(..., description="Protocol ID to updating team members for")
    team_members: List[TeamMemberForm] = Field(..., description="List of team members to set")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 456,
                "protocol_id": 123,
                "team_members": [
                    {
                        "user_id": 456,
                        "role": "editor",
                        "can_edit": True,
                        "can_manage_team": False
                    },
                    {
                        "user_id": 789,
                        "role": "viewer",
                        "can_edit": False,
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


class TeamMemberResponse(BaseModel):
    """Response model for a team member"""
    id: int
    protocol_id: int
    user_id: int
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str


class ReplaceTeamMembersResponse(BaseModel):
    """Response model for replacing team members"""
    protocol_id: int
    team_members: List[TeamMemberResponse]


async def get_protocol_by_id(db_session: DBSession, org_id: int, protocol_id: int) -> Optional[MyProtocol]:
    """Get protocol by ID and ensure it belongs to the organization"""
    stmt = select(MyProtocol).where(
        MyProtocol.org_id == org_id,
        MyProtocol.id == protocol_id
    )

    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()

async def delete_all_team_members(db_session: DBSession, protocol_id: int) -> int:
    """Delete all existing team members for a protocol"""
    
    # Delete all team members for this protocol
    delete_stmt = delete(ProtocolTeamMember).where(ProtocolTeamMember.protocol_id == protocol_id)
    await db_session.execute(delete_stmt)

    return True

async def handler(form: ManageTeamMembersForm, db: DBSession):
    try:
        # Validate protocol exists
        protocol = await get_protocol_by_id(db, form.org_id, form.protocol_id)
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Protocol with ID {form.protocol_id} and organization ID {form.org_id} not found",
                data=None
            )
        
        # Delete all existing team members first
        await delete_all_team_members(db, form.protocol_id)
        logger.info(f"Deleted existing team members for protocol {form.protocol_id}")

        added_members = []
        
        for member_form in form.team_members:
            # Create new team member
            new_team_member = ProtocolTeamMember(
                protocol_id=form.protocol_id,
                user_id=member_form.user_id,
                role=member_form.role,
                can_edit=member_form.can_edit,
                can_manage_team=member_form.can_manage_team
            )
            
            db.add(new_team_member)
            await db.flush()  # Flush to get the ID
            
            # Add to response list
            added_members.append(TeamMemberResponse(
                id=new_team_member.id,
                protocol_id=new_team_member.protocol_id,
                user_id=new_team_member.user_id,
                role=new_team_member.role,
                can_edit=new_team_member.can_edit,
                can_manage_team=new_team_member.can_manage_team,
                created_at=new_team_member.created_at.isoformat()
            ))

        # Commit all changes
        await db.commit()

        # Prepare response
        response = ReplaceTeamMembersResponse(
            protocol_id=form.protocol_id,
            team_members=added_members
        )
        
        message = f"Successfully updated team members for protocol {form.protocol_id}"

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error replacing team members: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error replacing team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = ManageTeamMembersForm(
        org_id=1,
        protocol_id=2,
        team_members=[
            TeamMemberForm(
                user_id=1,
                role="editor",
                can_edit=True,
                can_manage_team=False
            ),
            TeamMemberForm(
                user_id=2,
                role="viewer",
                can_edit=False,
                can_manage_team=False
            ),
            TeamMemberForm(
                user_id=3,
                role="admin",
                can_edit=True,
                can_manage_team=True
            ),
            TeamMemberForm(
                user_id=4,
                role="viewer",
                can_edit=False,
                can_manage_team=False
            )
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)