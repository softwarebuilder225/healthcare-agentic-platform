"""
Handler: Delete Deliverable
Delete a deliverable and its associated sections
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable


class DeleteDeliverableForm(BaseModel):
    """Form for deleting a deliverable"""
    deliverable_id: int = Field(..., description="Deliverable ID to delete")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: DeleteDeliverableForm, db: AsyncSession) -> StandardResponse:
    """
    Delete a deliverable (will cascade to sections)
    
    Args:
        form: Deliverable deletion form data
        db: Database session
        
    Returns:
        StandardResponse confirming deletion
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
        
        # Delete deliverable (cascade will handle related records)
        await db.delete(deliverable)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable deleted successfully",
            data={
                "deleted_deliverable_id": form.deliverable_id
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to delete deliverable: {str(e)}",
            data=None
        )


# Test function
async def test_delete_deliverable(db: AsyncSession):
    """Test deliverable deletion"""
    form = DeleteDeliverableForm(
        deliverable_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
