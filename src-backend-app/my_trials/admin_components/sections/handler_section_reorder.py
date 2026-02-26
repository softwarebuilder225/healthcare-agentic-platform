"""
Handler: Reorder Sections
Update display order of sections for a deliverable
"""

from pydantic import BaseModel, Field
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection


class ReorderSectionsForm(BaseModel):
    """Form for reordering sections"""
    trial_id: int = Field(..., description="Trial ID")
    deliverable_id: int = Field(..., description="Deliverable ID to reorder sections for")
    section_ids: List[int] = Field(..., description="List of section IDs in desired order")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ReorderSectionsForm, db: AsyncSession) -> StandardResponse:
    """
    Update the sequence_order of sections based on provided list order
    
    Args:
        form: Reorder sections form data
        db: Database session
        
    Returns:
        StandardResponse with reordered sections
    """
    try:
        # Verify the deliverable exists
        deliverable_result = await db.execute(
            select(MyTrialDeliverable).where(
                MyTrialDeliverable.id == form.deliverable_id,
                MyTrialDeliverable.trial_id == form.trial_id
            )
        )
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found",
                data=None
            )
        
        # Get all sections for this deliverable
        sections_query = select(MyTrialSection).where(
            MyTrialSection.deliverable_id == form.deliverable_id,
            MyTrialSection.trial_id == form.trial_id
        )
        sections_result = await db.execute(sections_query)
        sections = {s.id: s for s in sections_result.scalars().all()}
        
        # Validate all section IDs belong to this deliverable
        invalid_ids = set(form.section_ids) - set(sections.keys())
        if invalid_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid section IDs that don't belong to this deliverable: {list(invalid_ids)}",
                data=None
            )
        
        # Check if all deliverable sections are included in the list
        missing_ids = set(sections.keys()) - set(form.section_ids)
        if missing_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Missing section IDs from the deliverable. All sections must be included in the reorder list: {list(missing_ids)}",
                data=None
            )
        
        # Update sequence_order for each section based on position in list
        for index, section_id in enumerate(form.section_ids, start=1):
            section = sections[section_id]
            section.sequence_order = index
        
        # Commit changes
        await db.commit()
        
        # Get updated sections list
        updated_query = select(MyTrialSection).where(
            MyTrialSection.deliverable_id == form.deliverable_id,
            MyTrialSection.trial_id == form.trial_id
        ).order_by(MyTrialSection.sequence_order)
        
        updated_result = await db.execute(updated_query)
        updated_sections = updated_result.scalars().all()
        
        section_list = [
            {
                "id": s.id,
                "section_type": s.section_type.value if s.section_type else None,
                "section_name": s.section_name,
                "sequence_order": s.sequence_order,
                "status": s.status.value if s.status else None
            }
            for s in updated_sections
        ]
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Successfully reordered {len(section_list)} section(s)",
            data={
                "trial_id": form.trial_id,
                "deliverable_id": form.deliverable_id,
                "sections": section_list
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to reorder sections: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = ReorderSectionsForm(
        trial_id=1,
        deliverable_id=1,
        section_ids=[2, 1],
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
