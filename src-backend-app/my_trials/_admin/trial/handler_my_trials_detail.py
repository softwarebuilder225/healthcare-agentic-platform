import logging
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial
from common.utils.utils_user_details import _get_user_details

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class MyTrialsDetailForm(BaseModel):
    """Request model for retrieving trial details"""
    user_id: int = Field(..., description="ID of the user requesting the details")
    org_id: int = Field(..., description="Organization ID")
    my_trials_id: int = Field(..., description="Trial ID to retrieve")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "my_trials_id": 1
            }
        }
    }


class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_thumbnail_url: Optional[str] = None


class TeamMemberDetail(BaseModel):
    """Team member details in trial response"""
    user_id: int
    details: UserDetail
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str


class MyTrialsDetailResponse(BaseModel):
    """Response model for trial details"""
    id: int
    trial_uq_id: str
    org_id: int
    trial_id: str
    my_trials_version_name: str
    status: str
    tags: list[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Trial information (flattened from MyTrial)
    trial_title: Optional[str] = None
    conditions: Optional[list[str]] = None
    
    # Team members (deprecated - user will implement permissions later)
    # team_members: List[TeamMemberDetail] = Field(default_factory=list, description="Trial team members")


# Team member functionality deprecated - user implementing granular permissions
# async def get_trial_team_members(db_session: DBSession, trial_id: int):
#     """Get all team members for a trial - DEPRECATED"""
#     return []


async def handler(form: MyTrialsDetailForm, db: DBSession):
    try:
        # Simple query - all fields now in MyTrial
        query = select(MyTrial).where(
            MyTrial.id == form.my_trials_id,
            MyTrial.org_id == form.org_id
        )
        
        result = await db.execute(query)
        trial = result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found or access denied",
                data=None
            )
        
        # Prepare response (fields now in MyTrial directly)
        response = MyTrialsDetailResponse(
            id=trial.id,
            trial_uq_id=trial.trial_uq_id,
            org_id=trial.org_id,
            trial_id=trial.trial_display_id,
            my_trials_version_name=trial.trial_version,
            status=trial.status.value if hasattr(trial.status, 'value') else trial.status,
            tags=trial.tags or [],
            notes=trial.notes,
            created_at=trial.created_at.isoformat(),
            updated_at=trial.updated_at.isoformat(),
            trial_title=trial.trial_title,
            conditions=trial.conditions or [],
            # Team members deprecated - user implementing permissions
            # team_members=[]
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Trial details retrieved successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting trial details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting trial details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = MyTrialsDetailForm(
        user_id=41,
        org_id=1,
        my_trials_id=2
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
