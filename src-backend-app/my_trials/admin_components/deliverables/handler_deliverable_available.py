"""
Handler: List Available Deliverables
Get all reference deliverables with indication of which are added to the trial
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable
from common.sqlalchemy_models.my_trials._main.reference_tables import RefDeliverables


class AvailableDeliverablesForm(BaseModel):
    """Form for listing available deliverables"""
    module_uq_id: Optional[str] = Field(None, description="Optional module type filter")
    module_id: Optional[int] = Field(None, description="Optional module instance ID to check which deliverables are already added")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


class AvailableDeliverableItem(BaseModel):
    """Individual deliverable item"""
    deliverable_uq_id: str
    module_uq_id: str
    name: str
    description: Optional[str] = None
    stage: Optional[str] = None
    category: Optional[str] = None
    sequence_order: Optional[int] = None
    is_added: bool = Field(..., description="Whether this deliverable is added to the trial")
    deliverable_id: Optional[int] = Field(None, description="ID of the deliverable if added")


async def handler(form: AvailableDeliverablesForm, db: AsyncSession) -> StandardResponse:
    """
    Get all available deliverables from RefDeliverables with indication of which are added to trial
    
    Args:
        form: Available deliverables form data
        db: Database session
        
    Returns:
        StandardResponse with available deliverables list
    """
    try:
        # Get all reference deliverables
        ref_query = select(RefDeliverables).order_by(
            RefDeliverables.module_uq_id,
            RefDeliverables.sequence_order,
            RefDeliverables.name
        )
        
        # Apply module filter if provided
        if form.module_uq_id:
            ref_query = ref_query.where(RefDeliverables.module_uq_id == form.module_uq_id)
        
        ref_result = await db.execute(ref_query)
        ref_deliverables = ref_result.scalars().all()
        
        # Get existing deliverables for the module instance if provided
        existing_deliverables = {}
        if form.module_id is not None:
            existing_query = select(MyTrialDeliverable).where(
                MyTrialDeliverable.module_id == form.module_id
            )
            existing_result = await db.execute(existing_query)
            existing_deliverables = {d.deliverable_uq_id: d for d in existing_result.scalars().all()}
        
        # Build response with is_added flag
        available_deliverables = []
        for ref_deliverable in ref_deliverables:
            deliverable_uq_id_val = ref_deliverable.deliverable_uq_id
            is_added = deliverable_uq_id_val in existing_deliverables
            
            available_deliverables.append(
                AvailableDeliverableItem(
                    deliverable_uq_id=deliverable_uq_id_val.value,
                    module_uq_id=ref_deliverable.module_uq_id,
                    name=ref_deliverable.name,
                    description=ref_deliverable.description,
                    stage=ref_deliverable.stage,
                    category=ref_deliverable.category,
                    sequence_order=ref_deliverable.sequence_order,
                    is_added=is_added,
                    deliverable_id=existing_deliverables[deliverable_uq_id_val].id if is_added else None
                )
            )
        
        # Count statistics
        total_available = len(available_deliverables)
        total_added = sum(1 for d in available_deliverables if d.is_added)
        total_not_added = total_available - total_added
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {total_available} available deliverable(s)",
            data={
                "module_uq_id": form.module_uq_id,
                "module_id": form.module_id,
                "deliverables": [d.model_dump() for d in available_deliverables],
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
            message=f"Failed to retrieve available deliverables: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = AvailableDeliverablesForm(
        module_uq_id="kscribe",  # optional - omit to get all
        module_id=1,             # optional - omit to get all without is_added check
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
