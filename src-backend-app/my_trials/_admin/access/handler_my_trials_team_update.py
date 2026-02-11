import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TeamMemberInput(BaseModel):
    """Individual team member input"""
    user_id: int = Field(..., description="User ID to add to the team")
    role: str = Field(..., description="Role name for the team member")
    can_edit: bool = Field(default=False, description="Whether the user can edit the trial")
    can_manage_team: bool = Field(default=False, description="Whether the user can manage team members")


class UpdateTeamMembersForm(BaseModel):
    """Request model for updating team members for a trial. This will add new members, update existing ones, and remove any not in the list."""
    my_trials_id:   Optional[int] = Field(None, description="Trial ID to update team members for")
    team_members:   List[TeamMemberInput] = Field(..., description="Complete list of team members - will add new, update existing, and remove others")
    user_id:        Optional[int] = Field(None, description='USER ID')
    org_id:         Optional[int] = Field(None, description='Active Organization ID')

    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 123,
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


class DeletedMemberDetail(BaseModel):
    """Details of a deleted team member"""
    user_id: int
    role: str


class UpdateTeamMembersResponse(BaseModel):
    """Response model for updating team members"""
    my_trials_id: int
    added_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully added team members")
    updated_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully updated team members")
    deleted_members: List[DeletedMemberDetail] = Field(default_factory=list, description="Successfully deleted team members")
    invalid_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that don't exist in the system")
    total_added: int = Field(description="Total number of members added")
    total_updated: int = Field(description="Total number of members updated")
    total_deleted: int = Field(description="Total number of members deleted")
    total_invalid: int = Field(description="Total number of invalid members")


async def handler(form: UpdateTeamMembersForm, db: DBSession):
    """Team member update functionality has been deprecated."""
    return StandardResponse(
        status=ResponseStatus.SUCCESS,
        message="Team member update functionality has been deprecated",
        data=None
    )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = UpdateTeamMembersForm(
        my_trials_id=2,
        team_members=[
            {
                "user_id": 1,
                "role": "Admin",
                "can_edit": True,
                "can_manage_team": True
            }
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update team members result:", result)
