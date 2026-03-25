"""
Handler: Create Section Context
Create a new context item for a section
"""

from pydantic import BaseModel, Field
from typing import Optional, Any, Dict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection, MyTrialSectionContext


class CreateSectionContextForm(BaseModel):
    """Form for creating a section context item"""
    trial_id: int = Field(..., description="Trial ID")
    module_id: int = Field(..., description="Module ID")
    deliverable_id: int = Field(..., description="Deliverable ID")
    section_id: int = Field(..., description="Section ID to add context to")
    info_type: str = Field(..., max_length=50, description="Type of context (e.g. 'background', 'rationale', 'documentation')")
    info_content: Optional[str] = Field(None, description="Context content")
    info_metadata: Optional[Dict[str, Any]] = Field(None, description="Additional metadata as JSON")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateSectionContextForm, db: AsyncSession) -> StandardResponse:
    """
    Create a new context item for a section

    Args:
        form: Section context creation form data
        db: Database session

    Returns:
        StandardResponse with created context item data
    """
    try:
        # Verify section exists and belongs to the given hierarchy
        result = await db.execute(
            select(MyTrialSection).where(
                MyTrialSection.id == form.section_id,
                MyTrialSection.trial_id == form.trial_id,
                MyTrialSection.module_id == form.module_id,
                MyTrialSection.deliverable_id == form.deliverable_id
            )
        )
        section = result.scalar_one_or_none()

        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section not found or does not belong to the specified trial/module/deliverable",
                data=None
            )

        # Create new context item
        context = MyTrialSectionContext(
            section_id=form.section_id,
            info_type=form.info_type,
            info_content=form.info_content,
            info_metadata=form.info_metadata or {}
        )
        db.add(context)
        await db.commit()
        await db.refresh(context)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Section context created successfully",
            data={
                "id": context.id,
                "section_id": context.section_id,
                "info_type": context.info_type,
                "info_content": context.info_content,
                "info_metadata": context.info_metadata or {}
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create section context: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = CreateSectionContextForm(
        trial_id=3,
        module_id=5,
        deliverable_id=6,
        section_id=26,
        info_type="background",
        info_content="This section covers the trial background. for statistical considerations",
        user_id=33,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
