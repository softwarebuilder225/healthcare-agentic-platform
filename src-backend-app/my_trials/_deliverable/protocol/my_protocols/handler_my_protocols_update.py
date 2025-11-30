import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, and_

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials, MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.enum import MyTrialsStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateProtocolForm(BaseModel):
    """Request model for updating a protocol deliverable"""
    trial_id        : Optional[int] = Field(None, description="MyTrials ID")
    org_id          : Optional[int] = Field(None, description="Organization ID")
    tags            : Optional[List[str]] = Field(None, description="Tags to update")
    status          : Optional[str] = Field(None, description="Protocol deliverable status to update")
    notes           : Optional[str] = Field(None, description="Notes to update")

    model_config = {
        "json_schema_extra": {
            "example": {
                "trial_id": 1,
                "org_id": 149,
                "tags": ["oncology", "phase-3", "updated"],
                "status": "in_progress",
                "notes": "Updated protocol with new requirements"
            }
        }
    }


async def handler(form: UpdateProtocolForm, db: DBSession):
    try:
        # Find the trial to verify org_id
        trial_query = select(MyTrials).where(
            MyTrials.id == form.trial_id,
            MyTrials.org_id == form.org_id
        )
        
        trial_result = await db.execute(trial_query)
        trial = trial_result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found or access denied",
                data=None
            )
        
        # Find the protocol deliverable
        deliverable_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.my_trials_id == form.trial_id,
            MyTrialsDeliverables.deliverable_uq_id == 'full_protocol'
        )
        
        deliverable_result = await db.execute(deliverable_query)
        protocol_deliverable = deliverable_result.scalar_one_or_none()
        
        if not protocol_deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol deliverable not found",
                data=None
            )
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            protocol_deliverable.tags = list(set(form.tags))
        
        # Update status if provided
        if form.status is not None:
            protocol_deliverable.status = form.status
        
        # Update notes if provided
        if form.notes is not None:
            protocol_deliverable.notes = form.notes
        
        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Protocol deliverable updated successfully.",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating protocol deliverable: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating protocol deliverable: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = UpdateProtocolForm(
        org_id=149,
        trial_id=1,
        tags=["oncology", "phase-3"],
        status="in_progress",
        notes="Updated protocol with additional requirements"
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
