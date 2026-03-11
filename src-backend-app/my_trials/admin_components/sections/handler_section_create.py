"""
Handler: Create Section
Create one or more sections for a deliverable
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
import logging

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection, MyTrialDeliverable
from common.sqlalchemy_models.my_trials._main.reference_tables import RefSections
from common.sqlalchemy_models.my_trials._main.enum import SectionType
from my_trials.admin_components.sections.util_section_initialize import initialize_section_agents

logger = logging.getLogger(__name__)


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
        
    Features:
        - Creates sections from RefSections templates
        - Automatically initializes corresponding agent for each section
        - Agent type matches section type (e.g., objectives_endpoints section → objectives_endpoints agent)
        - Transactional: all-or-nothing (sections + agents must succeed together)
    """
    created_sections = []
    total_agents_created = 0
    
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
                    or_(
                        RefSections.deliverable_uq_id == deliverable.deliverable_type.value,
                        RefSections.deliverable_uq_id == '__all__',
                    ),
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
            
            # Initialize section data
            section_data = {
                "id": section.id,
                "trial_id": section.trial_id,
                "module_id": section.module_id,
                "deliverable_id": section.deliverable_id,
                "section_type": section.section_type.value if section.section_type else None,
                "section_name": section.section_name,
                "section_description": section.section_description,
                "sequence_order": section.sequence_order,
                "agents_created": 0,
                "agent_types": []
            }
            
            # Automatically initialize agent matching the section type
            # Agent type matches section type (e.g., objectives_endpoints section → objectives_endpoints agent)
            agent_config = [
                {
                    "agent_type": section_type.value  # Use section_type as agent_type
                }
            ]
            
            agent_result = await initialize_section_agents(
                db=db,
                deliverable_id=form.deliverable_id,
                section_id=section.id,
                agent_assignments=agent_config
            )
            
            section_data["agents_created"] = agent_result["agents_created"]
            section_data["agent_types"] = agent_result["agent_types"]
            total_agents_created += agent_result["agents_created"]
            
            logger.info(
                f"Initialized {agent_result['agents_created']} agents for section {section.id} "
                f"({section_type_str}): {agent_result['agent_types']}"
            )
            
            created_sections.append(section_data)
        
        # Commit all successful creates
        await db.commit()
        
        # Build success message
        message = f"Successfully created {len(created_sections)} section(s)"
        if total_agents_created > 0:
            message += f" with {total_agents_created} agent(s)"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data={
                "sections": created_sections,
                "summary": {
                    "sections_created": len(created_sections),
                    "agents_created": total_agents_created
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
            "objectives_endpoints",
        ],
        user_id=33,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
