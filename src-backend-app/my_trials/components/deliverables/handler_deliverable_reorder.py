"""
Handler: Reorder Deliverables
Update display order of deliverables for a trial
"""

from pydantic import BaseModel, Field
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial, MyTrialDeliverable


class ReorderDeliverablesForm(BaseModel):
    """Form for reordering deliverables"""
    trial_id: int = Field(..., description="Trial ID to reorder deliverables for")
    deliverable_ids: List[int] = Field(..., description="List of deliverable IDs in desired order")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ReorderDeliverablesForm, db: AsyncSession) -> StandardResponse:
    """
    Update the sequence_order of deliverables based on provided list order
    
    Args:
        form: Reorder deliverables form data
        db: Database session
        
    Returns:
        StandardResponse with reordered deliverables
    """
    try:
        # Verify the trial exists
        trial_result = await db.execute(
            select(MyTrial).where(MyTrial.id == form.trial_id)
        )
        trial = trial_result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found",
                data=None
            )
        
        # Get all deliverables for this trial
        deliverables_query = select(MyTrialDeliverable).where(
            MyTrialDeliverable.trial_id == form.trial_id
        )
        deliverables_result = await db.execute(deliverables_query)
        deliverables = {d.id: d for d in deliverables_result.scalars().all()}
        
        # Validate all deliverable IDs belong to this trial
        invalid_ids = set(form.deliverable_ids) - set(deliverables.keys())
        if invalid_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid deliverable IDs that don't belong to this trial: {list(invalid_ids)}",
                data=None
            )
        
        # Check if all trial deliverables are included in the list
        missing_ids = set(deliverables.keys()) - set(form.deliverable_ids)
        if missing_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Missing deliverable IDs from the trial. All deliverables must be included in the reorder list: {list(missing_ids)}",
                data=None
            )
        
        # Update sequence_order for each deliverable based on position in list
        for index, deliverable_id in enumerate(form.deliverable_ids, start=1):
            deliverable = deliverables[deliverable_id]
            deliverable.sequence_order = index
        
        # Commit changes
        await db.commit()
        
        # Get updated deliverables list
        updated_query = select(MyTrialDeliverable).where(
            MyTrialDeliverable.trial_id == form.trial_id
        ).order_by(MyTrialDeliverable.sequence_order)
        
        updated_result = await db.execute(updated_query)
        updated_deliverables = updated_result.scalars().all()
        
        deliverable_list = [
            {
                "id": d.id,
                "deliverable_type": d.deliverable_type.value if d.deliverable_type else None,
                "deliverable_name": d.deliverable_name,
                "sequence_order": d.sequence_order,
                "category": d.category,
                "stage": d.stage
            }
            for d in updated_deliverables
        ]
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Successfully reordered {len(deliverable_list)} deliverable(s)",
            data={
                "trial_id": form.trial_id,
                "deliverables": deliverable_list
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to reorder deliverables: {str(e)}",
            data=None
        )


# Test function
async def test_reorder_deliverables(db: AsyncSession):
    """Test deliverable reordering"""
    form = ReorderDeliverablesForm(
        trial_id=1,
        deliverable_ids=[5, 3, 1, 7, 2],
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
