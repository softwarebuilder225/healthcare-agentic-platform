import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial
from common.sqlalchemy_models.my_trials._main.enum import TrialStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditMyTrialsForm(BaseModel):
    """Request model for editing a trial"""
    my_trials_id        : Optional[int] = Field(None, description="Trial ID to edit")
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="User ID")
    
    # Basic trial fields
    trial_id            : Optional[str] = Field(None, description="Trial ID to update")
    my_trials_version_name : Optional[str] = Field(None, description="Version name to update")
    status              : Optional[str] = Field(None, description="Status to update")
    tags                : Optional[List[str]] = Field(None, description="Tags to update")
    notes               : Optional[str] = Field(None, description="Notes to update")
    
    # Trial information fields (now direct fields in MyTrial)
    trial_title         : Optional[str] = Field(None, description="Trial title to update")
    conditions          : Optional[List[str]] = Field(None, description="Conditions to update")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 1,
                "org_id": 456,
                "trial_id": "NCT04567890",
                "my_trials_version_name": "Version 2.0",
                "status": "in_progress",
                "tags": ["oncology", "updated"],
                "trial_title": "Updated Trial Title",
                "conditions": ["New Condition"]
            }
        }
    }


async def handler(form: EditMyTrialsForm, db: DBSession):
    try:
        # Find the trial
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
        
        # Update basic trial fields (fields now in MyTrial directly)
        if form.trial_id is not None:
            trial.trial_display_id = form.trial_id
        
        if form.my_trials_version_name is not None:
            trial.trial_version = form.my_trials_version_name
        
        if form.status is not None:
            trial.status = TrialStatus(form.status)
        
        if form.tags is not None:
            # Remove duplicates
            trial.tags = list(set(form.tags))
        
        if form.notes is not None:
            trial.notes = form.notes
        
        # Update trial info fields (now direct fields in MyTrial)
        if form.trial_title is not None:
            trial.trial_title = form.trial_title
        
        if form.conditions is not None:
            trial.conditions = form.conditions
        
        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Trial updated successfully",
            data=None
        )
        
    except ValueError as e:
        logger.error(f"Invalid status value: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Invalid status value: {str(e)}",
            data=None
        )
    except Exception as e:
        logger.error(f"Error editing trial: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error editing trial: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = EditMyTrialsForm(
        my_trials_id=2,
        org_id=1,
        trial_id="NCT04567890",
        my_trials_version_name="Version 2.0",
        status="in_progress",
        tags=["oncology", "updated"],
        trial_title="Updated Trial Title"
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
