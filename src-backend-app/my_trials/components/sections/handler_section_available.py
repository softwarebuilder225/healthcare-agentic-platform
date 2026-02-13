"""
Handler: List Available Sections
Get all reference sections for a deliverable with indication of which are added
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection
from common.sqlalchemy_models.my_trials._main.reference_tables import RefSections
from common.sqlalchemy_models.my_trials._main.enum import SectionType


class AvailableSectionsForm(BaseModel):
    """Form for listing available sections"""
    trial_id: int = Field(..., description="Trial ID")
    module_id: int = Field(..., description="Module ID")
    deliverable_id: int = Field(..., description="Deliverable ID to check sections for")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


class AvailableSectionItem(BaseModel):
    """Individual section item"""
    section_uq_id: str
    section_type: str
    title: str
    description: Optional[str] = None
    sequence_order: Optional[int] = None
    section_number: Optional[str] = None
    is_virtual: bool = False
    is_added: bool = Field(..., description="Whether this section is added to the deliverable")
    section_id: Optional[int] = Field(None, description="ID of the section if added")


async def handler(form: AvailableSectionsForm, db: AsyncSession) -> StandardResponse:
    """
    Get all available sections from RefSections for a deliverable with indication of which are added
    
    Args:
        form: Available sections form data
        db: Database session
        
    Returns:
        StandardResponse with available sections list
    """
    try:
        # Verify the deliverable exists and get its type
        deliv_result = await db.execute(
            select(MyTrialDeliverable).where(
                MyTrialDeliverable.id == form.deliverable_id,
                MyTrialDeliverable.trial_id == form.trial_id,
                MyTrialDeliverable.module_id == form.module_id
            )
        )
        deliverable = deliv_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Deliverable {form.deliverable_id} not found",
                data=None
            )
        
        # Get all reference sections for this deliverable type
        ref_query = select(RefSections).where(
            RefSections.deliverable_uq_id == deliverable.deliverable_type
        ).order_by(
            RefSections.sequence_order,
            RefSections.title
        )
        
        ref_result = await db.execute(ref_query)
        ref_sections = ref_result.scalars().all()
        
        # Get existing sections for this deliverable
        existing_query = select(MyTrialSection).where(
            MyTrialSection.deliverable_id == form.deliverable_id
        )
        existing_result = await db.execute(existing_query)
        existing_sections = {s.section_type: s for s in existing_result.scalars().all()}
        
        # Build response with is_added flag
        available_sections = []
        for ref_section in ref_sections:
            is_added = ref_section.section_type in existing_sections
            
            available_sections.append(
                AvailableSectionItem(
                    section_uq_id=ref_section.section_uq_id,
                    section_type=ref_section.section_type.value if ref_section.section_type else None,
                    title=ref_section.title,
                    description=ref_section.description,
                    sequence_order=ref_section.sequence_order,
                    section_number=ref_section.section_number,
                    is_virtual=ref_section.is_virtual,
                    is_added=is_added,
                    section_id=existing_sections[ref_section.section_type].id if is_added else None
                )
            )
        
        # Count statistics
        total_available = len(available_sections)
        total_added = sum(1 for s in available_sections if s.is_added)
        total_not_added = total_available - total_added
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {total_available} available section(s) for deliverable",
            data={
                "trial_id": form.trial_id,
                "module_id": form.module_id,
                "deliverable_id": form.deliverable_id,
                "deliverable_type": deliverable.deliverable_type.value if deliverable.deliverable_type else None,
                "sections": [s.model_dump() for s in available_sections],
                "summary": {
                    "total_available": total_available,
                    "total_added": total_added,
                    "total_not_added": total_not_added
                }
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to retrieve available sections: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = AvailableSectionsForm(
        trial_id=1,
        module_id=1,
        deliverable_id=1,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
