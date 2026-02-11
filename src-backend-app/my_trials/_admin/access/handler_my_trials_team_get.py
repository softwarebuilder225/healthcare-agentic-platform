import logging
from typing import List, Optional
from pydantic import BaseModel, Field

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetTeamMembersForm(BaseModel):
    """Request model for getting team members from a trial"""
    my_trials_id: Optional[int] = Field(None, description="Trial ID to get team members from")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 123
            }
        }
    }


class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_thumbnail_url: Optional[str] = None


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
    my_trials_id: int
    team_members: List[TeamMemberDetail] = Field(default_factory=list, description="Trial team members")
    total_members: int = Field(description="Total number of team members")


async def handler(form: GetTeamMembersForm, db: DBSession):
    """Team member get functionality has been deprecated."""
    return StandardResponse(
        status=ResponseStatus.SUCCESS,
        message="Team member get functionality has been deprecated",
        data=None
    )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = GetTeamMembersForm(
        my_trials_id=2
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Get team members result:", result)
