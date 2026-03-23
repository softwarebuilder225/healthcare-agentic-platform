"""
Handler: List Available Sections
Get all reference sections for a deliverable type with indication of which are added
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
from common.sqlalchemy_models.my_trials._main.reference_tables import RefSections


class AvailableSectionsForm(BaseModel):
    """Form for listing available sections"""
    deliverable_uq_id: str = Field(..., description="Deliverable type to list available sections for")
    deliverable_id: Optional[int] = Field(None, description="Optional deliverable instance ID to check which sections are already added")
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
    is_added: bool = Field(..., description="Whether this section is added to the deliverable instance")
    section_id: Optional[int] = Field(None, description="ID of the section if added")


async def handler(form: AvailableSectionsForm, db: AsyncSession) -> StandardResponse:
    """
    Get all available sections from RefSections for a deliverable type.
    Optionally checks which are already added if deliverable_id is provided.
    
    Args:
        form: Available sections form data
        db: Database session
        
    Returns:
        StandardResponse with available sections list
    """
    try:
        # Get all reference sections for this deliverable type, including __all__ virtual sections
        ref_query = select(RefSections).where(
            or_(
                RefSections.deliverable_uq_id == form.deliverable_uq_id,
                RefSections.deliverable_uq_id == '__all__',
            )
        ).order_by(
            RefSections.sequence_order,
            RefSections.title
        )
        
        ref_result = await db.execute(ref_query)
        ref_sections = ref_result.scalars().all()
        
        # Get existing sections for the deliverable instance if provided
        existing_sections = {}
        if form.deliverable_id is not None:
            existing_query = select(MyTrialSection).where(
                MyTrialSection.deliverable_id == form.deliverable_id,
                MyTrialSection.is_active == True,
            )
            existing_result = await db.execute(existing_query)
            existing_sections = {s.section_uq_id: s for s in existing_result.scalars().all()}
        
        # Build response with is_added flag
        available_sections = []
        for ref_section in ref_sections:
            is_added = ref_section.section_uq_id in existing_sections
            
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
                    section_id=existing_sections[ref_section.section_uq_id].id if is_added else None
                )
            )
        
        # Count statistics
        total_available = len(available_sections)
        total_added = sum(1 for s in available_sections if s.is_added)
        total_not_added = total_available - total_added
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {total_available} available section(s) for deliverable type '{form.deliverable_uq_id}'",
            data={
                "deliverable_uq_id": form.deliverable_uq_id,
                "deliverable_id": form.deliverable_id,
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
        deliverable_uq_id="full_protocol",
        deliverable_id=1,  # optional - omit to get all without is_added check
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
