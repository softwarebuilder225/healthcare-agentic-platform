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


class AddTeamMembersForm(BaseModel):
    """Request model for adding team members to a trial"""
    my_trials_id            : Optional[int] = Field(None, description="Trial ID to add team members to")
    team_members            : List[TeamMemberInput] = Field(..., description="List of team members to add")
    user_id                 : Optional[int] = Field(None, description='USER ID')
    org_id                  : Optional[int] = Field(None, description='Active Organization ID')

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
    details: Dict[str, Optional[str]]


class AddTeamMembersResponse(BaseModel):
    """Response model for adding team members"""
    my_trials_id: int
    added_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully added team members")
    skipped_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that were skipped (already exist)")
    invalid_users: List[Dict[str, Any]] = Field(default_factory=list, description="Users that don't exist in the system")
    total_added: int = Field(description="Total number of members added")
    total_skipped: int = Field(description="Total number of members skipped")
    total_invalid: int = Field(description="Total number of invalid users")


async def handler(form: AddTeamMembersForm, db: DBSession):
    """Team member add functionality has been deprecated."""
    return StandardResponse(
        status=ResponseStatus.SUCCESS,
        message="Team member add functionality has been deprecated",
        data=None
    )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = AddTeamMembersForm(
        my_trials_id=2,
        team_members=[
            {
                "user_id": 1,
                "role": "Admin",
                "can_edit": True,
                "can_manage_team": True
            },
            {
                "user_id": 41,
                "role": "Editor",
                "can_edit": True,
                "can_manage_team": False
            }
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add team members result:", result)
