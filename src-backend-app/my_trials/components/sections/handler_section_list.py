"""
Handler: List Sections
Get all sections for a deliverable
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
from common.sqlalchemy_models.my_trials._main.my_trial_workflow_stages import MyTrialWorkflowStage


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
            ).order_by(MyTrialSection.sequence_order, MyTrialSection.name)
        )
        sections = result.scalars().all()
        
        # Build response with workflow stage counts
        section_list = []
        for section in sections:
            # Count workflow stages
            stage_result = await db.execute(
                select(func.count(MyTrialWorkflowStage.id)).where(
                    MyTrialWorkflowStage.section_id == section.id
                )
            )
            stage_count = stage_result.scalar() or 0
            
            section_list.append({
                "id": section.id,
                "trial_id": section.trial_id,
                "module_id": section.module_id,
                "deliverable_id": section.deliverable_id,
                "name": section.name,
                "description": section.description,
                "sequence_order": section.sequence_order,
                "workflow_stage_count": stage_count,
                "created_at": section.created_at.isoformat() if section.created_at else None,
                "updated_at": section.updated_at.isoformat() if section.updated_at else None
            })
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(section_list)} sections",
            data={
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


# Test function
async def test_list_sections(db: AsyncSession):
    """Test section listing"""
    form = ListSectionsForm(
        trial_id=1,
        deliverable_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
