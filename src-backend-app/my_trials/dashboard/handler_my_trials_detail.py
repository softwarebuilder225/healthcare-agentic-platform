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
    my_trials_id: int = Field(..., description="Trial ID to retrieve")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "my_trials_id": 1
            }
        }
    }


class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_thumbnail_url: Optional[str] = None


class MyTrialsDetailResponse(BaseModel):
    """Response model for trial details"""
    id: int
    trial_uq_id: str
    trial_display_id: str
    trial_version: str
    status: str
    tags: list[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Trial identifiers
    trial_identifiers: Optional[list[str]] = None
    trial_title: Optional[str] = None
    official_title: Optional[str] = None
    
    # Trial info
    conditions: Optional[list[str]] = None
    interventions: Optional[list[str]] = None
    phase: Optional[str] = None
    study_type: Optional[str] = None
    primary_sponsors: Optional[list[str]] = None
    all_sponsors: Optional[list[str]] = None
    study_duration: Optional[str] = None
    target_enrollment: Optional[int] = None
    brief_summary: Optional[str] = None
    detailed_description: Optional[str] = None
    

async def handler(form: MyTrialsDetailForm, db: DBSession):
    try:
        # Simple query - all fields now in MyTrial
        query = select(MyTrial).where(
            MyTrial.id == form.my_trials_id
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
            trial_display_id=trial.trial_display_id,
            trial_version=trial.trial_version,
            status=trial.status if isinstance(trial.status, str) else trial.status.value,
            tags=trial.tags or [],
            notes=trial.notes,
            created_at=trial.created_at.isoformat(),
            updated_at=trial.updated_at.isoformat(),
            trial_identifiers=trial.trial_identifiers or [],
            trial_title=trial.trial_title,
            official_title=trial.official_title,
            conditions=trial.conditions or [],
            interventions=trial.interventions or [],
            phase=trial.phase,
            study_type=trial.study_type,
            primary_sponsors=trial.primary_sponsors or [],
            all_sponsors=trial.all_sponsors or [],
            study_duration=trial.study_duration,
            target_enrollment=trial.target_enrollment,
            brief_summary=trial.brief_summary,
            detailed_description=trial.detailed_description,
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
        my_trials_id=2
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
