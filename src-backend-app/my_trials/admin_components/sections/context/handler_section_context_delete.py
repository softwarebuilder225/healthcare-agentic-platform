"""
Handler: Delete Section Context
Delete a section context item
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSectionContext


class DeleteSectionContextForm(BaseModel):
    """Form for deleting a section context item"""
    context_id: int = Field(..., description="Context item ID to delete")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: DeleteSectionContextForm, db: AsyncSession) -> StandardResponse:
    """
    Delete a section context item

    Args:
        form: Section context deletion form data
        db: Database session

    Returns:
        StandardResponse confirming deletion
    """
    try:
        # Get context item
        result = await db.execute(
            select(MyTrialSectionContext).where(MyTrialSectionContext.id == form.context_id)
        )
        context = result.scalar_one_or_none()

        if not context:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section context item not found",
                data=None
            )

        await db.delete(context)
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Section context item deleted successfully",
            data={
                "deleted_context_id": form.context_id
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to delete section context: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = DeleteSectionContextForm(
        context_id=2,
        user_id=33,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
