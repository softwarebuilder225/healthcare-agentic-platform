"""
Handler: List Section Context
Get all context items for a section
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection, MyTrialSectionContext


class ListSectionContextForm(BaseModel):
    """Form for listing section context items"""
    section_id: int = Field(..., description="Section ID to retrieve context for")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ListSectionContextForm, db: AsyncSession) -> StandardResponse:
    """
    Get all context items for a section

    Args:
        form: List section context form data
        db: Database session

    Returns:
        StandardResponse with list of section context items
    """
    try:
        # Verify section exists
        result = await db.execute(
            select(MyTrialSection).where(MyTrialSection.id == form.section_id)
        )
        section = result.scalar_one_or_none()

        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section not found",
                data=None
            )

        # Get all context items for this section
        context_result = await db.execute(
            select(MyTrialSectionContext).where(
                MyTrialSectionContext.section_id == form.section_id
            )
        )
        contexts = context_result.scalars().all()

        context_list = [
            {
                "id": ctx.id,
                "section_id": ctx.section_id,
                "info_type": ctx.info_type,
                "info_content": ctx.info_content,
                "info_metadata": ctx.info_metadata or {}
            }
            for ctx in contexts
        ]

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(context_list)} context item(s)",
            data={
                "section_id": form.section_id,
                "section_name": section.section_name,
                "context": context_list,
                "total": len(context_list)
            }
        )

    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to list section context: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = ListSectionContextForm(
        section_id=25,
        user_id=33,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
