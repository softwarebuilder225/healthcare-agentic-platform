import logging
from typing import Optional, Any, Dict
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverableContext

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateDeliverableContextForm(BaseModel):
    """Form for updating a deliverable context item"""
    context_id: int = Field(..., description="Context item ID to update")
    info_type: Optional[str] = Field(None, max_length=50, description="Type of context (e.g. 'background', 'rationale', 'documentation')")
    info_content: Optional[str] = Field(None, description="Context content")
    info_metadata: Optional[Dict[str, Any]] = Field(None, description="Additional metadata as JSON")
    notes: Optional[str] = Field(None, description="Additional notes")
    tags: Optional[list] = Field(None, description="Tags for categorization")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: UpdateDeliverableContextForm, db: DBSession) -> StandardResponse:
    try:
        # Get context item
        result = await db.execute(
            select(MyTrialDeliverableContext).where(MyTrialDeliverableContext.id == form.context_id)
        )
        ctx = result.scalar_one_or_none()

        if not ctx:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable context item not found",
                data=None
            )

        # Only update fields that were explicitly set
        update_data = form.model_dump(exclude_unset=True, exclude={'context_id', 'user_id', 'org_id'})

        for field, value in update_data.items():
            if hasattr(ctx, field):
                setattr(ctx, field, value)

        await db.commit()
        await db.refresh(ctx)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable context updated successfully",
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
        logger.error(f"Error updating deliverable context: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update deliverable context: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = UpdateDeliverableContextForm(
        context_id=1,
        info_content="Updated context content",
        user_id=33,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev')
    print(result)
