import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial, MyTrialDeliverable
from common.sqlalchemy_models.my_trials._main.reference_tables import RefDeliverables
from common.sqlalchemy_models.my_trials._main.enum import DeliverableType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AvailableDeliverablesForm(BaseModel):
    """Request model for retrieving available deliverables"""
    user_id: int = Field(..., description="ID of the user requesting the deliverables")
    org_id: int = Field(..., description="Organization ID")
    my_trials_id: int = Field(..., description="Trial ID to check deliverables for")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "my_trials_id": 1
            }
        }
    }


class AvailableDeliverableResponse(BaseModel):
    """Response model for an available deliverable"""
    deliverable_uq_id: str
    name: str
    description: Optional[str] = None
    stage: Optional[str] = None
    category: Optional[str] = None
    display_order: Optional[int] = None
    notes: Optional[str] = None
    tags: List[str] = []
    is_added: bool = Field(..., description="Whether this deliverable is added to the trial")
    deliverable_id: Optional[int] = Field(None, description="ID of the deliverable if added")


async def handler(form: AvailableDeliverablesForm, db: DBSession):
    try:
        # Verify the trial exists
        trial_query = select(MyTrial).where(
            MyTrial.id == form.my_trials_id,
            MyTrial.org_id == form.org_id
        )
        trial_result = await db.execute(trial_query)
        trial = trial_result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found or access denied",
                data=None
            )
        
        # Get all reference deliverables
        ref_query = select(RefDeliverables).order_by(RefDeliverables.display_order, RefDeliverables.category, RefDeliverables.name)
        ref_result = await db.execute(ref_query)
        ref_deliverables = ref_result.scalars().all()
        
        # Get existing deliverables for this trial
        existing_query = select(MyTrialDeliverable).where(
            MyTrialDeliverable.trial_id == form.my_trials_id
        )
        existing_result = await db.execute(existing_query)
        existing_deliverables = {d.deliverable_uq_id: d for d in existing_result.scalars().all()}
        
        # Build response with is_added flag
        available_deliverables = []
        for ref_deliverable in ref_deliverables:
            deliverable_uq_id = ref_deliverable.deliverable_uq_id
            is_added = deliverable_uq_id in existing_deliverables
            
            available_deliverables.append(
                AvailableDeliverableResponse(
                    deliverable_uq_id=deliverable_uq_id.value,
                    name=ref_deliverable.name,
                    description=ref_deliverable.description,
                    stage=ref_deliverable.stage,
                    category=ref_deliverable.category,
                    display_order=ref_deliverable.display_order,
                    notes=ref_deliverable.notes,
                    tags=ref_deliverable.tags or [],
                    is_added=is_added,
                    deliverable_id=existing_deliverables[deliverable_uq_id].id if is_added else None
                )
            )
        
        # Count statistics
        total_available = len(available_deliverables)
        total_added = sum(1 for d in available_deliverables if d.is_added)
        total_not_added = total_available - total_added
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {total_available} available deliverable(s)",
            data={
                "my_trials_id": form.my_trials_id,
                "trial_id": trial.trial_id,
                "deliverables": [d.model_dump() for d in available_deliverables],
                "summary": {
                    "total_available": total_available,
                    "total_added": total_added,
                    "total_not_added": total_not_added
                }
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving available deliverables: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving available deliverables: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = AvailableDeliverablesForm(
        user_id=41,
        org_id=1,
        my_trials_id=2
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
