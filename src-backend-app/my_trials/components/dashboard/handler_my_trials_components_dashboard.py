"""
Handler: Trial Components Dashboard
Get complete hierarchical structure of a trial including modules, deliverables, sections, and stages
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrialModule,
    MyTrialDeliverable,
    MyTrialSection,
    MyTrialStage
)


class TrialComponentsForm(BaseModel):
    """Form for getting trial components"""
    trial_id: int = Field(..., description="Trial ID to get components for")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: TrialComponentsForm, db: AsyncSession) -> StandardResponse:
    """
    Get complete hierarchical structure of trial
    Returns modules with nested deliverables, sections, and stages
    
    Args:
        form: Trial components form data
        db: Database session
        
    Returns:
        StandardResponse with hierarchical structure
    """
    try:
        # Load modules with all nested relationships
        result = await db.execute(
            select(MyTrialModule)
            .where(MyTrialModule.trial_id == form.trial_id)
            .options(
                selectinload(MyTrialModule.deliverables).selectinload(MyTrialDeliverable.sections).selectinload(MyTrialSection.stages)
            )
            .order_by(MyTrialModule.sequence_order.nullslast(), MyTrialModule.module_name)
        )
        modules = result.scalars().all()
        
        # Build hierarchical structure
        components = []
        for module in modules:
            module_data = {
                "id": module.id,
                "module_uq_id": module.module_type.value if module.module_type else None,
                "name": module.module_name,
                "sequence_order": module.sequence_order if module.sequence_order is not None else 0
            }
            
            # Sort deliverables by sequence_order
            sorted_deliverables = sorted(
                module.deliverables,
                key=lambda d: (d.sequence_order is None, d.sequence_order, d.deliverable_name)
            )
            
            deliverables_list = []
            for deliverable in sorted_deliverables:
                deliverable_data = {
                    "id": deliverable.id,
                    "deliverable_uq_id": deliverable.deliverable_type.value if deliverable.deliverable_type else None,
                    "name": deliverable.deliverable_name,
                    "sequence_order": deliverable.sequence_order if deliverable.sequence_order is not None else 0
                }
                
                # Sort sections by sequence_order
                sorted_sections = sorted(
                    deliverable.sections,
                    key=lambda s: (s.sequence_order is None, s.sequence_order, s.section_name)
                )
                
                sections_list = []
                for section in sorted_sections:
                    section_data = {
                        "id": section.id,
                        "section_uq_id": section.section_type.value if section.section_type else None,
                        "name": section.section_name,
                        "sequence_order": section.sequence_order if section.sequence_order is not None else 0
                    }
                    
                    # Sort stages by sequence_order
                    sorted_stages = sorted(
                        section.stages,
                        key=lambda st: (st.sequence_order is None, st.sequence_order, st.stage_name)
                    )
                    
                    stages_list = []
                    for stage in sorted_stages:
                        stage_data = {
                            "id": stage.id,
                            "stage_uq_id": stage.stage_type,
                            "name": stage.stage_name,
                            "sequence_order": stage.sequence_order if stage.sequence_order is not None else 0
                        }
                        stages_list.append(stage_data)
                    
                    if stages_list:
                        section_data["stages"] = stages_list
                    sections_list.append(section_data)
                
                if sections_list:
                    deliverable_data["sections"] = sections_list
                deliverables_list.append(deliverable_data)
            
            if deliverables_list:
                module_data["deliverables"] = deliverables_list
            components.append(module_data)
        
        # Calculate summary statistics
        total_modules = len(components)
        total_deliverables = sum(len(m.get("deliverables", [])) for m in components)
        total_sections = sum(
            len(d.get("sections", [])) 
            for m in components 
            for d in m.get("deliverables", [])
        )
        total_stages = sum(
            len(s.get("stages", [])) 
            for m in components 
            for d in m.get("deliverables", [])
            for s in d.get("sections", [])
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved trial components: {total_modules} modules, {total_deliverables} deliverables, {total_sections} sections, {total_stages} stages",
            data={
                "trial_id": form.trial_id,
                "components": components,
                "summary": {
                    "total_modules": total_modules,
                    "total_deliverables": total_deliverables,
                    "total_sections": total_sections,
                    "total_stages": total_stages
                }
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get trial components: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = TrialComponentsForm(
        trial_id=1,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
