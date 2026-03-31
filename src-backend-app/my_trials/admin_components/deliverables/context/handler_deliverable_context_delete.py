import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverableContext

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteDeliverableContextForm(BaseModel):
    """Form for deleting a deliverable context item"""
    context_id: int = Field(..., description="Context item ID to delete")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: DeleteDeliverableContextForm, db: DBSession) -> StandardResponse:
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

        await db.delete(ctx)
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable context item deleted successfully",
            data={
                "deleted_context_id": form.context_id
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error deleting deliverable context: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to delete deliverable context: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = DeleteDeliverableContextForm(
        context_id=1,
        user_id=33,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev')
    print(result)
