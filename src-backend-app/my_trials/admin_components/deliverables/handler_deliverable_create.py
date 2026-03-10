"""
Handler: Create Deliverable
Create one or more deliverables for a module
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialModule, MyTrialSection
from common.sqlalchemy_models.my_trials._main.reference_tables import RefDeliverables, RefSections
from common.sqlalchemy_models.my_trials._main.enum import DeliverableType
from my_trials.admin_components.sections.util_section_initialize import initialize_section_agents
import logging

logger = logging.getLogger(__name__)


class CreateDeliverableForm(BaseModel):
    """Form for creating one or more deliverables"""
    trial_id: int = Field(..., description="Trial ID")
    module_id: int = Field(..., description="Module ID")
    deliverables: List[str] = Field(..., description="List of deliverable_uq_id strings to create")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateDeliverableForm, db: AsyncSession) -> StandardResponse:
    """
    Create one or more deliverables for a module based on RefDeliverables definitions.
    Automatically initializes all sections marked with auto_initialize=true.
    All deliverables must be valid or none will be created.
    
    Args:
        form: Deliverable creation form data with list of deliverables
        db: Database session
        
    Returns:
        StandardResponse with list of created deliverables or error
    """
    created_deliverables = []
    total_sections_created = 0
    total_agents_created = 0
    
    try:
        # Verify module exists once
        module_result = await db.execute(
            select(MyTrialModule).where(
                MyTrialModule.id == form.module_id,
                MyTrialModule.trial_id == form.trial_id
            )
        )
        module = module_result.scalar_one_or_none()
        if not module:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Module {form.module_id} not found for trial {form.trial_id}",
                data=None
            )
        
        for deliverable_uq_id in form.deliverables:
            # Look up reference deliverable using string
            ref_deliv_result = await db.execute(
                select(RefDeliverables).where(RefDeliverables.deliverable_uq_id == deliverable_uq_id)
            )
            ref_deliv = ref_deliv_result.scalar_one_or_none()
            
            if not ref_deliv:
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Reference deliverable '{deliverable_uq_id}' not found",
                    data=None
                )
            
            # Convert to DeliverableType enum for storage
            try:
                deliverable_type = DeliverableType(deliverable_uq_id)
            except ValueError:
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid deliverable type: {deliverable_uq_id}",
                    data=None
                )
            
            # Check for duplicate: same deliverable_type already added to this module
            existing_check = await db.execute(
                select(MyTrialDeliverable).where(
                    MyTrialDeliverable.module_id == form.module_id,
                    MyTrialDeliverable.deliverable_type == deliverable_type
                )
            )
            if existing_check.scalar_one_or_none():
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Deliverable '{deliverable_uq_id}' already exists for this module",
                    data=None
                )

            # Use values from reference deliverable
            deliverable_name = ref_deliv.name
            deliverable_description = ref_deliv.description
            
            # Auto-assign sequence_order from ref sequence_order
            sequence_order = ref_deliv.sequence_order
            
            # Create deliverable
            deliverable = MyTrialDeliverable(
                trial_id=form.trial_id,
                module_id=form.module_id,
                deliverable_type=deliverable_type,
                deliverable_name=deliverable_name,
                deliverable_description=deliverable_description,
                stage=ref_deliv.stage,
                category=ref_deliv.category,
                sequence_order=sequence_order,
                created_by=form.user_id
            )
            
            db.add(deliverable)
            await db.flush()  # Flush to get ID
            
            # Auto-initialize sections marked with auto_initialize=true in RefSections
            sections_created = 0
            agents_created = 0
            auto_init_sections = []

            ref_sections_result = await db.execute(
                select(RefSections).where(
                    RefSections.module_uq_id == module.module_type.value,
                    RefSections.deliverable_uq_id.in_([deliverable_uq_id, '__all__']),
                    RefSections.auto_initialize == True
                ).order_by(RefSections.sequence_order)
            )
            all_ref_sections = ref_sections_result.scalars().all()
            # For __all__ sections, only include if applicable_deliverables is None or contains this deliverable
            ref_sections = [
                s for s in all_ref_sections
                if s.deliverable_uq_id != '__all__'
                or s.applicable_deliverables is None
                or deliverable_uq_id in s.applicable_deliverables
            ]
            
            for ref_section in ref_sections:
                section_type_enum = ref_section.section_type
                section = MyTrialSection(
                    trial_id=form.trial_id,
                    module_id=form.module_id,
                    deliverable_id=deliverable.id,
                    section_type=section_type_enum,
                    section_name=ref_section.title,
                    section_description=ref_section.description,
                    sequence_order=ref_section.sequence_order,
                    created_by=form.user_id
                )
                
                db.add(section)
                await db.flush()
                
                sections_created += 1
                
                agent_config = [{"agent_type": ref_section.section_type.value}]
                
                try:
                    agent_result = await initialize_section_agents(
                        db=db,
                        deliverable_id=deliverable.id,
                        section_id=section.id,
                        agent_assignments=agent_config
                    )
                    
                    agents_created += agent_result["agents_created"]
                    
                    auto_init_sections.append({
                        "section_id": section.id,
                        "section_type": ref_section.section_type.value,
                        "section_name": ref_section.title,
                        "agents_created": agent_result["agents_created"]
                    })
                    
                    logger.info(
                        f"Auto-initialized section '{ref_section.title}' ({ref_section.section_type.value}) "
                        f"with {agent_result['agents_created']} agent(s) for deliverable {deliverable.id}"
                    )
                except Exception as e:
                    logger.warning(
                        f"Failed to initialize agent for section '{ref_section.title}': {str(e)}"
                    )
            
            total_sections_created += sections_created
            total_agents_created += agents_created
            
            created_deliverables.append({
                "id": deliverable.id,
                "trial_id": deliverable.trial_id,
                "module_id": deliverable.module_id,
                "deliverable_type": deliverable.deliverable_type.value if deliverable.deliverable_type else None,
                "deliverable_name": deliverable.deliverable_name,
                "deliverable_description": deliverable.deliverable_description,
                "stage": deliverable.stage,
                "category": deliverable.category,
                "sequence_order": deliverable.sequence_order,
                "auto_initialized_sections": auto_init_sections,
                "sections_count": sections_created,
                "agents_count": agents_created
            })
        
        # Commit all successful creates
        await db.commit()
        
        # Build success message
        message = f"Successfully created {len(created_deliverables)} deliverable(s)"
        if total_sections_created > 0:
            message += f" with {total_sections_created} auto-initialized section(s)"
        if total_agents_created > 0:
            message += f" and {total_agents_created} agent(s)"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data={
                "deliverables": created_deliverables,
                "summary": {
                    "deliverables_created": len(created_deliverables),
                    "sections_created": total_sections_created,
                    "agents_created": total_agents_created
                }
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create deliverables: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = CreateDeliverableForm(
        trial_id=1,
        module_id=1,
        deliverables=[
            "full_protocol",
            "clinical_study_report"
        ],
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
