import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrials, MyTrialsTeamMember
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteTeamMembersForm(BaseModel):
    """Request model for deleting team members from a trial"""
    my_trials_id:   Optional[int] = Field(None, description="Trial ID to delete team members from")
    user_ids:       List[int] = Field(..., description="List of user IDs to remove from the team")
    user_id:        Optional[int] = Field(None, description='USER ID')
    org_id:         Optional[int] = Field(None, description='Active Organization ID')

    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 123,
                "user_ids": [456, 789, 101]
            }
        }
    }


class DeletedMemberDetail(BaseModel):
    """Details of a deleted team member"""
    user_id: int
    role: str


class DeleteTeamMembersResponse(BaseModel):
    """Response model for deleting team members"""
    my_trials_id: int
    deleted_members: List[DeletedMemberDetail] = Field(default_factory=list, description="Successfully deleted team members")
    not_found_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that weren't in the team")
    total_deleted: int = Field(description="Total number of members deleted")
    total_not_found: int = Field(description="Total number of members not found in team")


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
        
        deleted_members = []
        not_found_members = []
        
        # Process each user ID
        for user_id in form.user_ids:
            # Get the team member record
            member_query = select(MyTrialsTeamMember).where(
                MyTrialsTeamMember.my_trials_id == form.my_trials_id,
                MyTrialsTeamMember.user_id == user_id
            )
            member_result = await db.execute(member_query)
            existing_member = member_result.scalar_one_or_none()
            
            if not existing_member:
                not_found_members.append({
                    "user_id": user_id,
                    "reason": "User is not a team member"
                })
                continue
            
            # Store the member info before deletion
            deleted_members.append(
                DeletedMemberDetail(
                    user_id=existing_member.user_id,
                    role=existing_member.role
                )
            )
            
            # Delete the member
            await db.delete(existing_member)
        
        # Commit all changes
        await db.commit()
        
        response = DeleteTeamMembersResponse(
            my_trials_id=form.my_trials_id,
            deleted_members=deleted_members,
            not_found_members=not_found_members,
            total_deleted=len(deleted_members),
            total_not_found=len(not_found_members)
        )
        
        message = f"Successfully processed team member deletions for trial {form.my_trials_id}. Deleted: {len(deleted_members)}, Not found: {len(not_found_members)}"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error deleting team members for trial {form.my_trials_id}: {str(e)}")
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
        user_ids=[1]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Delete team members result:", result)
