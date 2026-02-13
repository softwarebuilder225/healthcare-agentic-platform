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


class SectionItem(BaseModel):
    """Single section to create"""
    section_type: str = Field(..., description="Section type from SectionType enum")
    name: Optional[str] = Field(None, min_length=1, max_length=255, description="Override section name")
    description: Optional[str] = Field(None, description="Override section description")


class CreateSectionForm(BaseModel):
    """Form for creating one or more sections"""
    trial_id: int = Field(..., description="Trial ID")
    module_id: int = Field(..., description="Module ID")
    deliverable_id: int = Field(..., description="Deliverable ID")
    sections: List[SectionItem] = Field(..., description="List of sections to create")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateSectionForm, db: AsyncSession) -> StandardResponse:
    """
    Create one or more sections for a deliverable based on RefSections definitions
    
    Args:
        form: Section creation form data with list of sections
        db: Database session
        
    Returns:
        StandardResponse with list of created sections and any errors
    """
    created_sections = []
    errors = []
    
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
        
        for section_item in form.sections:
            try:
                # Convert to SectionType enum
                try:
                    section_type = SectionType(section_item.section_type)
                except ValueError:
                    errors.append({"section_type": section_item.section_type, "error": f"Invalid section type: {section_item.section_type}"})
                    continue
                
                # Look up reference section
                ref_section_result = await db.execute(
                    select(RefSections).where(
                        RefSections.deliverable_uq_id == deliverable.deliverable_type,
                        RefSections.section_type == section_type
                    )
                )
                ref_section = ref_section_result.scalar_one_or_none()
                
                if not ref_section:
                    errors.append({"section_type": section_item.section_type, "error": f"Reference section '{section_item.section_type}' not found for deliverable type '{deliverable.deliverable_type.value}'"})
                    continue
                
                # Use provided values or fall back to reference defaults
                section_name = section_item.name or ref_section.title
                section_description = section_item.description or ref_section.description
                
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
                
            except Exception as e:
                errors.append({"section_type": section_item.section_type, "error": str(e)})
        
        # Commit all successful creates
        await db.commit()
        
        # Determine status
        if not created_sections and errors:
            status = ResponseStatus.ERROR
            message = f"Failed to create any sections. {len(errors)} errors occurred."
        elif created_sections and errors:
            status = ResponseStatus.SUCCESS
            message = f"Created {len(created_sections)} section(s). {len(errors)} error(s) occurred."
        else:
            status = ResponseStatus.SUCCESS
            message = f"Successfully created {len(created_sections)} section(s)"
        
        return StandardResponse(
            status=status,
            message=message,
            data={
                "created": created_sections,
                "errors": errors,
                "summary": {
                    "total_requested": len(form.sections),
                    "created": len(created_sections),
                    "failed": len(errors)
                }
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create sections: {str(e)}",
            data=None
        )


# Test function
async def test_create_section(db: AsyncSession):
    """Test section creation"""
    form = CreateSectionForm(
        trial_id=1,
        module_id=1,
        deliverable_id=1,
        sections=[
            SectionItem(section_type="objectives_endpoints"),
            SectionItem(section_type="study_design")
        ],
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
