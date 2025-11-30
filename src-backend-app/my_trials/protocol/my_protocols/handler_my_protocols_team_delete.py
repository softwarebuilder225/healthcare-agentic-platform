import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from sqlalchemy import select, and_, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrials as MyProtocol, MyTrialsTeamMember as ProtocolTeamMember
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteTeamMembersForm(BaseModel):
    """Request model for deleting team members from a protocol"""
    protocol_id:    Optional[int]   = Field(None, description="Protocol ID to remove team members from")
    user_ids:       List[int]       = Field(..., description="List of user IDs to remove from the team")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "protocol_id": 123,
                "user_ids": [456, 789, 101]
            }
        }
    }


class DeletedTeamMemberDetail(BaseModel):
    """Details of a deleted team member"""
    user_id: int
    role: str
    was_admin: bool = Field(description="Whether the deleted member was an admin")


class DeleteTeamMembersResponse(BaseModel):
    """Response model for deleting team members"""
    protocol_id: int
    deleted_members: List[DeletedTeamMemberDetail] = Field(default_factory=list, description="Successfully deleted team members")
    not_found_users: List[int] = Field(default_factory=list, description="User IDs that were not found in the team")
    total_deleted: int = Field(description="Total number of members deleted")
    total_not_found: int = Field(description="Total number of user IDs not found")


async def handler(form: DeleteTeamMembersForm, db: DBSession):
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
        
        # Remove duplicates from user IDs
        unique_user_ids = list(set(form.user_ids))
        
        # Get existing team members that match the user IDs to delete
        existing_members_query = select(ProtocolTeamMember).where(
            and_(
                ProtocolTeamMember.protocol_id == form.protocol_id,
                ProtocolTeamMember.user_id.in_(unique_user_ids)
            )
        )
        existing_result = await db.execute(existing_members_query)
        existing_members = existing_result.scalars().all()
        
        # Track which users were found and which weren't
        found_user_ids = {member.user_id for member in existing_members}
        not_found_user_ids = [user_id for user_id in unique_user_ids if user_id not in found_user_ids]
        
        deleted_members = []
        
        # Process each existing member for deletion
        for member in existing_members:
            deleted_member_detail = DeletedTeamMemberDetail(
                user_id=member.user_id,
                role=member.role,
                was_admin=member.can_manage_team
            )
            deleted_members.append(deleted_member_detail)
            logger.info(f"Deleting user {member.user_id} with role '{member.role}' from protocol {form.protocol_id}")
        
        # Delete the team members
        if existing_members:
            delete_query = delete(ProtocolTeamMember).where(
                and_(
                    ProtocolTeamMember.protocol_id == form.protocol_id,
                    ProtocolTeamMember.user_id.in_(found_user_ids)
                )
            )
            await db.execute(delete_query)
        
        # Log not found users
        for user_id in not_found_user_ids:
            logger.info(f"User {user_id} not found in protocol {form.protocol_id} team members")
        
        # Commit all changes
        await db.commit()
        
        response = DeleteTeamMembersResponse(
            protocol_id=form.protocol_id,
            deleted_members=deleted_members,
            not_found_users=not_found_user_ids,
            total_deleted=len(deleted_members),
            total_not_found=len(not_found_user_ids)
        )
        
        message = f"Successfully processed team member deletions for protocol {form.protocol_id}. Deleted: {len(deleted_members)}, Not found: {len(not_found_user_ids)}"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error deleting team members from protocol {form.protocol_id}: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = DeleteTeamMembersForm(
        protocol_id=1,
        user_ids=[200]  # 999 is a non-existent user to test not_found handling
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Delete team members result:", result)