import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from sqlalchemy import select, and_, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials, MyTrialsTeamMember


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteTeamMembersForm(BaseModel):
    """Request model for deleting team members from a trial"""
    my_trials_id: Optional[int] = Field(None, description="Trial ID to remove team members from")
    user_ids: List[int] = Field(..., description="List of user IDs to remove from the team")
    user_id: Optional[int] = Field(None, description='Current user ID (for authorization)')

    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 123,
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
    my_trials_id: int
    deleted_members: List[DeletedTeamMemberDetail] = Field(default_factory=list, description="Successfully deleted team members")
    not_found_users: List[int] = Field(default_factory=list, description="User IDs that were not found in the team")
    total_deleted: int = Field(description="Total number of members deleted")
    total_not_found: int = Field(description="Total number of user IDs not found")


async def handler(form: DeleteTeamMembersForm, db: DBSession):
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
        
        # Remove duplicates from user IDs
        unique_user_ids = list(set(form.user_ids))
        
        # Get all existing team members for this trial (used for both authorization and deletion)
        existing_members_query = select(
            MyTrialsTeamMember.user_id,
            MyTrialsTeamMember.role,
            MyTrialsTeamMember.can_manage_team
        ).where(
            MyTrialsTeamMember.my_trials_id == form.my_trials_id
        )
        existing_result = await db.execute(existing_members_query)
        all_existing_members = existing_result.all()
        existing_members_map = {member.user_id: member for member in all_existing_members}
        
        # Authorization check: Verify the current user has permission to manage team members
        user_team_member = existing_members_map.get(form.user_id)
        
        if not user_team_member or not user_team_member.can_manage_team:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="You do not have permission to manage team members for this trial",
                data=None
            )
        
        # Filter members to delete from the ones we already fetched
        existing_members = [member for member in all_existing_members if member.user_id in unique_user_ids]
        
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
            logger.info(f"Deleting user {member.user_id} with role '{member.role}' from trial {form.my_trials_id}")

        # Delete the team members using bulk delete
        if found_user_ids:
            delete_query = delete(MyTrialsTeamMember).where(
                and_(
                    MyTrialsTeamMember.my_trials_id == form.my_trials_id,
                    MyTrialsTeamMember.user_id.in_(found_user_ids)
                )
            )
            await db.execute(delete_query)
        
        # Log not found users
        for user_id in not_found_user_ids:
            logger.info(f"User {user_id} not found in trial {form.my_trials_id} team members")

        # Commit all changes
        await db.commit()
        
        response = DeleteTeamMembersResponse(
            my_trials_id=form.my_trials_id,
            deleted_members=deleted_members,
            not_found_users=not_found_user_ids,
            total_deleted=len(deleted_members),
            total_not_found=len(not_found_user_ids)
        )

        message = f"Successfully processed team member deletions for trial {form.my_trials_id}. Deleted: {len(deleted_members)}, Not found: {len(not_found_user_ids)}"

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error deleting team members from trial {form.my_trials_id}: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = DeleteTeamMembersForm(
        my_trials_id=2,
        user_ids=[10, 11, 12, 999]  # 999 is a non-existent user to test not_found handling
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Delete team members result:", result)
