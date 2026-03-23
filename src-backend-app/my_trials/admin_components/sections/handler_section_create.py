"""
Handler: Create Section
Create one or more sections for a deliverable
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
import logging

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection, MyTrialDeliverable
from common.sqlalchemy_models.my_trials._main.reference_tables import RefSections

logger = logging.getLogger(__name__)


class CreateSectionForm(BaseModel):
    """Form for creating one or more sections"""
    trial_id: int = Field(..., description="Trial ID")
    module_id: int = Field(..., description="Module ID")
    deliverable_id: int = Field(..., description="Deliverable ID")
    sections: List[str] = Field(..., description="List of section_uq_id strings to create")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateSectionForm, db: AsyncSession) -> StandardResponse:
    """
    Create one or more sections for a deliverable based on RefSections definitions.
    Each entry in form.sections is a section_uq_id (e.g. 'full_protocol_study_design').
    All sections must be valid or none will be created.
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
        
        for section_uq_id_str in form.sections:
            # Look up reference section by section_uq_id
            ref_section_result = await db.execute(
                select(RefSections).where(
                    RefSections.section_uq_id == section_uq_id_str
                )
            )
            ref_section = ref_section_result.scalar_one_or_none()

            if not ref_section:
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Reference section '{section_uq_id_str}' not found",
                    data=None
                )

            # Check for duplicate
            existing_check = await db.execute(
                select(MyTrialSection).where(
                    MyTrialSection.deliverable_id == form.deliverable_id,
                    MyTrialSection.section_uq_id == section_uq_id_str
                )
            )
            if existing_check.scalar_one_or_none():
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Section '{section_uq_id_str}' already exists for this deliverable",
                    data=None
                )

            # Create section
            section = MyTrialSection(
                trial_id=form.trial_id,
                module_id=form.module_id,
                deliverable_id=form.deliverable_id,
                section_uq_id=ref_section.section_uq_id,
                agent_id=ref_section.agent_id,
                section_type=ref_section.section_type,
                section_name=ref_section.title,
                section_description=ref_section.description,
                sequence_order=ref_section.sequence_order,
                created_by=form.user_id
            )

            db.add(section)
            await db.flush()  # Flush to get ID

            section_data = {
                "id": section.id,
                "trial_id": section.trial_id,
                "module_id": section.module_id,
                "deliverable_id": section.deliverable_id,
                "section_uq_id": section.section_uq_id,
                "section_type": section.section_type.value if section.section_type else None,
                "section_name": section.section_name,
                "section_description": section.section_description,
                "sequence_order": section.sequence_order,
            }

            created_sections.append(section_data)
        
        # Commit all successful creates
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Successfully created {len(created_sections)} section(s)",
            data={
                "sections": created_sections,
                "summary": {
                    "sections_created": len(created_sections),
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


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # Create sections with automatic agent initialization
    request = CreateSectionForm(
        trial_id=4,
        module_id=15,
        deliverable_id=18,
        sections=[
            "full_protocol_objectives_endpoints",
        ],
        user_id=33,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
