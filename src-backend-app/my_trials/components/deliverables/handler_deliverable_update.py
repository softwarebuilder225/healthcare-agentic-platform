"""
Handler: Update Deliverable
Update an existing deliverable
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection


class UpdateDeliverableForm(BaseModel):
    """Form for updating a deliverable"""
    deliverable_id: int = Field(..., description="Deliverable ID to update")
    deliverable_name: Optional[str] = Field(None, min_length=1, max_length=255, description="Deliverable name")
    deliverable_description: Optional[str] = Field(None, description="Deliverable description")
    stage: Optional[str] = Field(None, description="Regulatory stage")
    category: Optional[str] = Field(None, description="Deliverable category")
    status: Optional[str] = Field(None, description="Deliverable status")
    notes: Optional[str] = Field(None, description="Deliverable notes")
    tags: Optional[List[str]] = Field(None, description="Deliverable tags")
    module_id: Optional[int] = Field(None, description="Move to different module")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: UpdateDeliverableForm, db: AsyncSession) -> StandardResponse:
    """
    Update an existing deliverable - only updates fields that were explicitly provided
    
    Args:
        form: Deliverable update form data
        db: Database session
        
    Returns:
        StandardResponse with updated deliverable data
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
        
        # Get only fields that were explicitly set (allows null values)
        update_data = form.model_dump(exclude_unset=True, exclude={'deliverable_id', 'user_id', 'org_id'})
        
        # Update fields dynamically
        for field, value in update_data.items():
            if hasattr(deliverable, field):
                setattr(deliverable, field, value)
        
        # Special handling for tags - remove duplicates if provided
        if 'tags' in update_data and update_data['tags'] is not None:
            deliverable.tags = list(set(update_data['tags']))
        
        deliverable.updated_by = form.user_id
        
        await db.commit()
        await db.refresh(deliverable)
        
        # Count sections
        section_result = await db.execute(
            select(func.count(MyTrialSection.id)).where(
                MyTrialSection.deliverable_id == form.deliverable_id
            )
        )
        section_count = section_result.scalar() or 0
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable updated successfully",
            data={
                "id": deliverable.id,
                "trial_id": deliverable.trial_id,
                "module_id": deliverable.module_id,
                "deliverable_type": deliverable.deliverable_type.value if deliverable.deliverable_type else None,
                "deliverable_name": deliverable.deliverable_name,
                "deliverable_description": deliverable.deliverable_description,
                "stage": deliverable.stage,
                "category": deliverable.category,
                "status": deliverable.status.value if deliverable.status else None,
                "notes": deliverable.notes,
                "tags": deliverable.tags or [],
                "section_count": section_count,
                "created_at": deliverable.created_at.isoformat() if deliverable.created_at else None,
                "updated_at": deliverable.updated_at.isoformat() if deliverable.updated_at else None
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update deliverable: {str(e)}",
            data=None
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update deliverable: {str(e)}",
            data=None
        )


# Test function
async def test_update_deliverable(db: AsyncSession):
    """Test deliverable update"""
    form = UpdateDeliverableForm(
        deliverable_id=1,
        deliverable_name="Updated Deliverable Name",
        deliverable_description="Updated description",
        stage="Pre-IND",
        category="Protocol Documents",
        status="in_progress",
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
