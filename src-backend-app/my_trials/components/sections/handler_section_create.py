"""
Handler: Create Section
Create one or more sections for a deliverable
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection, MyTrialDeliverable
from common.sqlalchemy_models.my_trials._main.reference_tables import RefSections
from common.sqlalchemy_models.my_trials._main.enum import SectionType


class CreateSectionForm(BaseModel):
    """Form for creating one or more sections"""
    trial_id: int = Field(..., description="Trial ID")
    module_id: int = Field(..., description="Module ID")
    deliverable_id: int = Field(..., description="Deliverable ID")
    sections: List[str] = Field(..., description="List of section_type strings to create")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateSectionForm, db: AsyncSession) -> StandardResponse:
    """
    Create one or more sections for a deliverable based on RefSections definitions
    All sections must be valid or none will be created.
    
    Args:
        form: Section creation form data with list of sections
        db: Database session
        
    Returns:
        StandardResponse with list of created sections or error
    """
    created_sections = []
    
    try:
        # Verify deliverable exists and get its type once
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
        
        for section_type_str in form.sections:
            # Convert to SectionType enum
            try:
                section_type = SectionType(section_type_str)
            except ValueError:
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid section type: {section_type_str}",
                    data=None
                )
            
            # Check for duplicate section
            existing_check = await db.execute(
                select(MyTrialSection).where(
                    MyTrialSection.deliverable_id == form.deliverable_id,
                    MyTrialSection.section_type == section_type
                )
            )
            if existing_check.scalar_one_or_none():
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Section '{section_type_str}' already exists for this deliverable",
                    data=None
                )
            
            # Look up reference section
            ref_section_result = await db.execute(
                select(RefSections).where(
                    RefSections.deliverable_uq_id == deliverable.deliverable_type,
                    RefSections.section_type == section_type
                )
            )
            ref_section = ref_section_result.scalar_one_or_none()
            
            if not ref_section:
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Reference section '{section_type_str}' not found for deliverable type '{deliverable.deliverable_type.value}'",
                    data=None
                )
            
            # Use values from reference section
            section_name = ref_section.title
            section_description = ref_section.description
            
            # Auto-assign sequence_order from ref sequence_order
            sequence_order = ref_section.sequence_order
            
            # Create section
            section = MyTrialSection(
                trial_id=form.trial_id,
                module_id=form.module_id,
                deliverable_id=form.deliverable_id,
                section_type=section_type,
                section_name=section_name,
                section_description=section_description,
                sequence_order=sequence_order,
                created_by=form.user_id
            )
            
            db.add(section)
            await db.flush()  # Flush to get ID
            
            created_sections.append({
                "id": section.id,
                "trial_id": section.trial_id,
                "module_id": section.module_id,
                "deliverable_id": section.deliverable_id,
                "section_type": section.section_type.value if section.section_type else None,
                "section_name": section.section_name,
                "section_description": section.section_description,
                "sequence_order": section.sequence_order
            })
        
        # Commit all successful creates
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Successfully created {len(created_sections)} section(s)",
            data=created_sections
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create sections: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = CreateSectionForm(
        trial_id=1,
        module_id=1,
        deliverable_id=1,
        sections=[
            "objectives_endpoints",
            "study_design"
        ],
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
