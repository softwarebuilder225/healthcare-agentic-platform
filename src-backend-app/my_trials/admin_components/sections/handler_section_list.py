"""
Handler: List Sections
Get all sections for a deliverable
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection, MyTrialStage, MyTrialModule
from common.sqlalchemy_models.my_trials._main.reference_tables import RefSections


class ListSectionsForm(BaseModel):
    """Form for listing sections"""
    trial_id: int = Field(..., description="Trial ID")
    deliverable_id: int = Field(..., description="Deliverable ID to filter sections")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ListSectionsForm, db: AsyncSession) -> StandardResponse:
    """
    Get all sections for a deliverable
    
    Args:
        form: List sections form data
        db: Database session
        
    Returns:
        StandardResponse with list of sections
    """
    try:
        # Get all sections for the deliverable
        result = await db.execute(
            select(MyTrialSection).where(
                MyTrialSection.deliverable_id == form.deliverable_id,
                MyTrialSection.trial_id == form.trial_id
            ).order_by(MyTrialSection.sequence_order.nullslast(), MyTrialSection.created_at)
        )
        sections = result.scalars().all()
        
        # Build is_virtual lookup from RefSections for the module this deliverable belongs to
        module_result = await db.execute(
            select(MyTrialModule).where(
                MyTrialModule.id == sections[0].module_id
            )
        ) if sections else None
        module = module_result.scalar_one_or_none() if module_result else None

        if module:
            ref_result = await db.execute(
                select(RefSections.section_type, RefSections.is_virtual).where(
                    RefSections.module_uq_id == module.module_uq_id.value
                )
            )
            is_virtual_by_type = {row.section_type: row.is_virtual for row in ref_result}
        else:
            is_virtual_by_type = {}

        section_list = []
        for section in sections:
            # Count stages
            stage_result = await db.execute(
                select(func.count(MyTrialStage.id)).where(
                    MyTrialStage.section_id == section.id
                )
            )
            stage_count = stage_result.scalar() or 0
            
            section_list.append({
                "id": section.id,
                "trial_id": section.trial_id,
                "module_id": section.module_id,
                "deliverable_id": section.deliverable_id,
                "section_type": section.section_type.value if section.section_type else None,
                "section_name": section.section_name,
                "section_description": section.section_description,
                "sequence_order": section.sequence_order,
                "status": section.status.value if section.status else None,
                "notes": section.notes,
                "tags": section.tags or [],
                "can_assign_workflow": not is_virtual_by_type.get(section.section_type, True),
                "is_virtual": is_virtual_by_type.get(section.section_type, False),
                "workflow_stage_count": stage_count,
                "created_at": section.created_at.isoformat() if section.created_at else None,
                "updated_at": section.updated_at.isoformat() if section.updated_at else None
            })
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(section_list)} section(s)",
            data={
                "trial_id": form.trial_id,
                "sections": section_list,
                "total": len(section_list)
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to list sections: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = ListSectionsForm(
        trial_id=1,
        deliverable_id=29,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
