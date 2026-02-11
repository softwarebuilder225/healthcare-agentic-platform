import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus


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
    """Team member delete functionality has been deprecated."""
    return StandardResponse(
        status=ResponseStatus.SUCCESS,
        message="Team member delete functionality has been deprecated",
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
