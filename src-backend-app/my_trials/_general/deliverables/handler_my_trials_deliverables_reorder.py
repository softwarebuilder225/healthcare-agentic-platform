import logging
from typing import List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials, MyTrialsDeliverables

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class ReorderDeliverablesForm(BaseModel):
    """Request model for reordering deliverables"""
    user_id: int = Field(..., description="ID of the user making the update")
    org_id: int = Field(..., description="Organization ID")
    my_trials_id: int = Field(..., description="Trial ID to reorder deliverables for")
    deliverable_ids: List[int] = Field(..., description="List of deliverable IDs in desired order")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "my_trials_id": 1,
                "deliverable_ids": [5, 3, 1, 7, 2]
            }
        }
    }


async def handler(form: ReorderDeliverablesForm, db: DBSession):
    try:
        # Verify the trial exists
        trial_query = select(MyTrials).where(
            MyTrials.id == form.my_trials_id,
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
        
        # Get all deliverables for this trial
        deliverables_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.my_trials_id == form.my_trials_id
        )
        deliverables_result = await db.execute(deliverables_query)
        deliverables = {d.id: d for d in deliverables_result.scalars().all()}
        
        # Validate all deliverable IDs belong to this trial
        invalid_ids = set(form.deliverable_ids) - set(deliverables.keys())
        if invalid_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid deliverable IDs that don't belong to this trial: {list(invalid_ids)}",
                data=None
            )
        
        # Check if all trial deliverables are included in the list
        missing_ids = set(deliverables.keys()) - set(form.deliverable_ids)
        if missing_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Missing deliverable IDs from the trial. All deliverables must be included in the reorder list: {list(missing_ids)}",
                data=None
            )
        
        # Update display_order for each deliverable based on position in list
        for index, deliverable_id in enumerate(form.deliverable_ids, start=1):
            deliverable = deliverables[deliverable_id]
            deliverable.display_order = index
        
        # Commit changes
        await db.commit()
        
        # Get updated deliverables list
        updated_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.my_trials_id == form.my_trials_id
        ).order_by(MyTrialsDeliverables.display_order)
        
        updated_result = await db.execute(updated_query)
        updated_deliverables = updated_result.scalars().all()
        
        deliverable_list = [
            {
                "id": d.id,
                "deliverable_uq_id": d.deliverable_uq_id.value,
                "name": d.name,
                "display_order": d.display_order,
                "category": d.category,
                "stage": d.stage
            }
            for d in updated_deliverables
        ]
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Successfully reordered {len(deliverable_list)} deliverable(s)",
            data={
                "my_trials_id": form.my_trials_id,
                "deliverables": deliverable_list
            }
        )
        
    except Exception as e:
        logger.error(f"Error reordering deliverables: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error reordering deliverables: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = ReorderDeliverablesForm(
        user_id=41,
        org_id=1,
        my_trials_id=2,
        deliverable_ids=[5, 3, 1, 7, 2]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
