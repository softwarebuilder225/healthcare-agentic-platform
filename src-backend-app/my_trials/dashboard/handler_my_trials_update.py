import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateMyTrialsForm(BaseModel):
    """Request model for updating a trial"""
    my_trials_id    : Optional[int] = Field(None, description="Trial ID to update")
    user_id         : Optional[int] = Field(None, description="User ID")
    tags            : Optional[List[str]] = Field(None, description="Tags to update")
    status          : Optional[str] = Field(None, description="Trial status to update")
    notes           : Optional[str] = Field(None, description="Notes to update")

    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 1,
                "tags": ["oncology", "phase-3", "updated"],
                "status": "in_progress",
                "notes": "Updated trial with new requirements"
            }
        }
    }


async def handler(form: UpdateMyTrialsForm, db: DBSession):
    try:
        # Find the trial by ID
        query = select(MyTrial).where(MyTrial.id == form.my_trials_id)
        
        result = await db.execute(query)
        trial = result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found",
                data=None
            )
        
        # Update tags if explicitly sent (including null)
        if 'tags' in form.model_fields_set:
            if form.tags is not None:
                # Convert tags to set to remove duplicates, then back to list
                trial.tags = list(set(form.tags))
            else:
                trial.tags = None
        
        # Update status if explicitly sent (including null)
        if 'status' in form.model_fields_set:
            trial.status = form.status
        
        # Update notes if explicitly sent (including null)
        if 'notes' in form.model_fields_set:
            trial.notes = form.notes
        
        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Trial updated successfully.",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating trial: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating trial: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = UpdateMyTrialsForm(
        my_trials_id=2,
        tags=["oncology", "phase-3"],
        status="active",
        notes="Updated trial with additional requirements"
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
