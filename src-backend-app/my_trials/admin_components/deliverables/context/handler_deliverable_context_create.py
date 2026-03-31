import logging
from typing import Optional, Any, Dict
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialDeliverableContext

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class CreateDeliverableContextForm(BaseModel):
    """Form for creating a deliverable context item"""
    trial_id: int = Field(..., description="Trial ID")
    module_id: int = Field(..., description="Module ID")
    deliverable_id: int = Field(..., description="Deliverable ID to add context to")
    info_type: str = Field(..., max_length=50, description="Type of context (e.g. 'background', 'rationale', 'documentation')")
    info_content: Optional[str] = Field(None, description="Context content")
    info_metadata: Optional[Dict[str, Any]] = Field(None, description="Additional metadata as JSON")
    notes: Optional[str] = Field(None, description="Additional notes")
    tags: Optional[list] = Field(default_factory=list, description="Tags for categorization")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateDeliverableContextForm, db: DBSession) -> StandardResponse:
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

        # Create new context item
        ctx = MyTrialDeliverableContext(
            deliverable_id=form.deliverable_id,
            info_type=form.info_type,
            info_content=form.info_content,
            info_metadata=form.info_metadata or {},
            notes=form.notes,
            tags=form.tags or []
        )
        db.add(ctx)
        await db.commit()
        await db.refresh(ctx)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable context created successfully",
            data={
                "id": ctx.id,
                "deliverable_id": ctx.deliverable_id,
                "info_type": ctx.info_type,
                "info_content": ctx.info_content,
                "info_metadata": ctx.info_metadata or {},
                "notes": ctx.notes,
                "tags": ctx.tags or []
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error creating deliverable context: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create deliverable context: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = CreateDeliverableContextForm(
        trial_id=3,
        module_id=5,
        deliverable_id=6,
        info_type="background",
        info_content="This section covers the trial background for statistical considerations",
        user_id=33,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev')
    print(result)
