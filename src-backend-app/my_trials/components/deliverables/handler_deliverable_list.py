"""
Handler: List Deliverables
Get all deliverables for a trial/module
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection


class ListDeliverablesForm(BaseModel):
    """Form for listing deliverables"""
    trial_id: int = Field(..., description="Trial ID to list deliverables for")
    module_id: Optional[int] = Field(None, description="Optional module ID to filter")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ListDeliverablesForm, db: AsyncSession) -> StandardResponse:
    """
    Get all deliverables for a trial (optionally filtered by module)
    
    Args:
        form: List deliverables form data
        db: Database session
        
    Returns:
        StandardResponse with list of deliverables
    """
    try:
        # Build query
        query = select(MyTrialDeliverable).where(
            MyTrialDeliverable.trial_id == form.trial_id
        )
        
        if form.module_id is not None:
            query = query.where(MyTrialDeliverable.module_id == form.module_id)
        
        query = query.order_by(MyTrialDeliverable.sequence_order, MyTrialDeliverable.created_at)
        
        # Get deliverables
        result = await db.execute(query)
        deliverables = result.scalars().all()
        
        # Build response with section counts
        deliverable_list = []
        for deliverable in deliverables:
            # Count sections
            section_result = await db.execute(
                select(func.count(MyTrialSection.id)).where(
                    MyTrialSection.deliverable_id == deliverable.id
                )
            )
            section_count = section_result.scalar() or 0
            
            deliverable_list.append({
                "id": deliverable.id,
                "trial_id": deliverable.trial_id,
                "module_id": deliverable.module_id,
                "deliverable_type": deliverable.deliverable_type.value if deliverable.deliverable_type else None,
                "deliverable_name": deliverable.deliverable_name,
                "deliverable_description": deliverable.deliverable_description,
                "workflow_definition_id": deliverable.workflow_definition_id,
                "stage": deliverable.stage,
                "category": deliverable.category,
                "sequence_order": deliverable.sequence_order,
                "status": deliverable.status.value if deliverable.status else None,
                "notes": deliverable.notes,
                "tags": deliverable.tags or [],
                "section_count": section_count,
                "created_at": deliverable.created_at.isoformat() if deliverable.created_at else None,
                "updated_at": deliverable.updated_at.isoformat() if deliverable.updated_at else None
            })
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(deliverable_list)} deliverable(s)",
            data={
                "trial_id": form.trial_id,
                "deliverables": deliverable_list,
                "total": len(deliverable_list)
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to list deliverables: {str(e)}",
            data=None
        )


# Test function
async def test_list_deliverables(db: AsyncSession):
    """Test deliverable listing"""
    form = ListDeliverablesForm(
        trial_id=1,
        module_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
