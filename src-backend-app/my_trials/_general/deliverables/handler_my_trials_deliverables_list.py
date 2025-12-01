import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, and_

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials, MyTrialsDeliverables

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class MyTrialsDeliverablesListForm(BaseModel):
    """Request model for retrieving deliverables for a trial"""
    user_id: int = Field(..., description="ID of the user requesting the deliverables")
    org_id: int = Field(..., description="Organization ID")
    my_trials_id: int = Field(..., description="Trial ID to retrieve deliverables for")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "my_trials_id": 1
            }
        }
    }


class DeliverableResponse(BaseModel):
    """Response model for a deliverable"""
    id: int
    deliverable_uq_id: str
    workflow_definition_id: Optional[int] = None
    name: str
    description: Optional[str] = None
    stage: Optional[str] = None
    category: Optional[str] = None
    display_order: Optional[int] = None
    status: str
    notes: Optional[str] = None
    tags: List[str] = []
    created_at: str
    updated_at: str


async def handler(form: MyTrialsDeliverablesListForm, db: DBSession):
    try:
        # Verify the trial exists (for Kitsa manage API, no org filtering needed)
        trial_query = select(MyTrials).where(MyTrials.id == form.my_trials_id)
        trial_result = await db.execute(trial_query)
        trial = trial_result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found",
                data=None
            )
        
        # Get all deliverables for this trial
        deliverables_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.my_trials_id == form.my_trials_id
        ).order_by(MyTrialsDeliverables.display_order, MyTrialsDeliverables.created_at)
        
        result = await db.execute(deliverables_query)
        deliverables = result.scalars().all()
        
        # Build response
        deliverable_responses = [
            DeliverableResponse(
                id=deliverable.id,
                deliverable_uq_id=deliverable.deliverable_uq_id.value,
                workflow_definition_id=deliverable.workflow_definition_id,
                name=deliverable.name,
                description=deliverable.description,
                stage=deliverable.stage,
                category=deliverable.category,
                display_order=deliverable.display_order,
                status=deliverable.status.value,
                notes=deliverable.notes,
                tags=deliverable.tags or [],
                created_at=deliverable.created_at.isoformat(),
                updated_at=deliverable.updated_at.isoformat()
            )
            for deliverable in deliverables
        ]
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(deliverable_responses)} deliverable(s) for trial",
            data={
                "my_trials_id": form.my_trials_id,
                "trial_id": trial.trial_id,
                "deliverables": [d.model_dump() for d in deliverable_responses]
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving deliverables: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving deliverables: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = MyTrialsDeliverablesListForm(
        user_id=41,
        org_id=149,
        my_trials_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
