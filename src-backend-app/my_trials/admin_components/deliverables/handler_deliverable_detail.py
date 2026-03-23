"""
Handler: Get Deliverable Detail
Get detailed information for a specific deliverable
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection


class DeliverableDetailForm(BaseModel):
    """Form for getting deliverable details"""
    deliverable_id: int = Field(..., description="Deliverable ID to retrieve")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: DeliverableDetailForm, db: AsyncSession) -> StandardResponse:
    """
    Get detailed information for a specific deliverable
    
    Args:
        form: Deliverable detail form data
        db: Database session
        
    Returns:
        StandardResponse with deliverable details
    """
    try:
        # Get deliverable
        result = await db.execute(
            select(MyTrialDeliverable).where(
                MyTrialDeliverable.id == form.deliverable_id
            )
        )
        deliverable = result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found",
                data=None
            )
        
        # Count sections
        section_result = await db.execute(
            select(func.count(MyTrialSection.id)).where(
                MyTrialSection.deliverable_id == form.deliverable_id
            )
        )
        section_count = section_result.scalar() or 0
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable retrieved successfully",
            data={
                "id": deliverable.id,
                "trial_id": deliverable.trial_id,
                "module_id": deliverable.module_id,
                "deliverable_uq_id": deliverable.deliverable_uq_id.value if deliverable.deliverable_uq_id else None,
                "deliverable_name": deliverable.deliverable_name,
                "deliverable_description": deliverable.deliverable_description,
                "stage": deliverable.stage,
                "category": deliverable.category,
                "sequence_order": deliverable.sequence_order,
                "status": deliverable.status.value if deliverable.status else None,
                "section_count": section_count,
                "created_at": deliverable.created_at.isoformat() if deliverable.created_at else None,
                "updated_at": deliverable.updated_at.isoformat() if deliverable.updated_at else None
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get deliverable details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = DeliverableDetailForm(
        deliverable_id=1,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
