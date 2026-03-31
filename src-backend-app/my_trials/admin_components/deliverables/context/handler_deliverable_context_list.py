import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialDeliverableContext

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TrialContextListForm(BaseModel):
    """Request model for retrieving contexts for a deliverable"""
    trial_id: int = Field(..., description="Trial ID")
    module_id: int = Field(..., description="Module ID")
    deliverable_id: int = Field(..., description="Deliverable ID to retrieve contexts for")
    user_id: Optional[int] = None
    org_id: Optional[int] = None

    model_config = {
        "json_schema_extra": {
            "example": {
                "trial_id": 3,
                "module_id": 5,
                "deliverable_id": 6,
                "user_id": 123,
                "org_id": 456
            }
        }
    }


async def handler(form: TrialContextListForm, db: DBSession):
    try:
        # Verify the deliverable exists and belongs to the given trial/module
        deliverable_result = await db.execute(
            select(MyTrialDeliverable).where(
                MyTrialDeliverable.id == form.deliverable_id,
                MyTrialDeliverable.trial_id == form.trial_id,
                MyTrialDeliverable.module_id == form.module_id
            )
        )
        deliverable = deliverable_result.scalar_one_or_none()

        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found or does not belong to the specified trial/module",
                data=None
            )

        # Get all contexts for this deliverable
        context_result = await db.execute(
            select(MyTrialDeliverableContext).where(
                MyTrialDeliverableContext.deliverable_id == form.deliverable_id
            )
        )
        contexts = context_result.scalars().all()

        context_list = [
            {
                "id": ctx.id,
                "deliverable_id": ctx.deliverable_id,
                "info_type": ctx.info_type,
                "info_content": ctx.info_content,
                "info_metadata": ctx.info_metadata or {},
                "notes": ctx.notes,
                "tags": ctx.tags or []
            }
            for ctx in contexts
        ]

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(context_list)} context item(s)",
            data={
                "deliverable_id": form.deliverable_id,
                "deliverable_name": deliverable.deliverable_name,
                "context": context_list,
                "total": len(context_list)
            }
        )

    except Exception as e:
        logger.error(f"Error retrieving deliverable contexts: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving deliverable contexts: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = TrialContextListForm(
        trial_id=1,
        module_id=5,
        deliverable_id=5,
        user_id=33,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev')
    print(result)
