import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials, MyTrialsInfo
from common.sqlalchemy_models.my_trials._general.enum import MyTrialsStatus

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
    
    # Trial information fields (only fields that exist in MyTrialsInfo model)
    trial_title         : Optional[str] = Field(None, description="Trial title to update")
    conditions          : Optional[List[str]] = Field(None, description="Conditions to update")
    trial_info          : Optional[str] = Field(None, description="Trial information to update")
    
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
                "conditions": ["New Condition"],
                "trial_info": "Updated trial information"
            }
        }
    }


async def handler(form: EditMyTrialsForm, db: DBSession):
    try:
        # Find the trial
        query = select(MyTrials).where(
            MyTrials.id == form.my_trials_id,
            MyTrials.org_id == form.org_id
        )
        
        result = await db.execute(query)
        trial = result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found or access denied",
                data=None
            )
        
        # Update basic trial fields
        if form.trial_id is not None:
            trial.trial_id = form.trial_id
        
        if form.my_trials_version_name is not None:
            trial.my_trials_version_name = form.my_trials_version_name
        
        if form.status is not None:
            trial.status = MyTrialsStatus(form.status)
        
        if form.tags is not None:
            # Remove duplicates
            trial.tags = list(set(form.tags))
        
        if form.notes is not None:
            trial.notes = form.notes
        
        # Check if we need to update trial info
        trial_info_fields = {
            'trial_title': form.trial_title,
            'conditions': form.conditions,
            'trial_info': form.trial_info,
        }
        
        # Filter out None values
        trial_info_updates = {k: v for k, v in trial_info_fields.items() if v is not None}
        
        if trial_info_updates:
            # Get existing trial info
            info_query = select(MyTrialsInfo).where(MyTrialsInfo.my_trials_id == trial.id)
            info_result = await db.execute(info_query)
            trial_info = info_result.scalar_one_or_none()
            
            if trial_info:
                # Update existing trial info
                for key, value in trial_info_updates.items():
                    # Handle conditions list - remove duplicates
                    if key == 'conditions' and value is not None:
                        value = list(set(value))
                    setattr(trial_info, key, value)
            else:
                # Create new trial info if it doesn't exist
                trial_info = MyTrialsInfo(
                    my_trials_id=trial.id,
                    **trial_info_updates
                )
                # Handle conditions list - remove duplicates
                if trial_info.conditions:
                    trial_info.conditions = list(set(trial_info.conditions))
                db.add(trial_info)
        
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
