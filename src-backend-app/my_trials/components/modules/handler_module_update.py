"""
Handler: Update Module
Update an existing module
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialModule, MyTrialDeliverable


class UpdateModuleForm(BaseModel):
    """Form for updating a module"""
    module_id: int = Field(..., description="Module ID to update")
    module_name: Optional[str] = Field(None, min_length=1, max_length=255, description="Module name")
    module_description: Optional[str] = Field(None, description="Module description")
    status: Optional[str] = Field(None, description="Module status")
    notes: Optional[str] = Field(None, description="Module notes")
    tags: Optional[List[str]] = Field(None, description="Module tags")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: UpdateModuleForm, db: AsyncSession) -> StandardResponse:
    """
    Update an existing module - only updates fields that were explicitly provided
    
    Args:
        form: Module update form data
        db: Database session
        
    Returns:
        StandardResponse with updated module data
    """
    try:
        # Get module
        result = await db.execute(
            select(MyTrialModule).where(
                MyTrialModule.id == form.module_id
            )
        )
        module = result.scalar_one_or_none()
        
        if not module:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Module not found",
                data=None
            )
        
        # Get only fields that were explicitly set (allows null values)
        update_data = form.model_dump(exclude_unset=True, exclude={'module_id', 'user_id', 'org_id'})
        
        # Update fields dynamically
        for field, value in update_data.items():
            if hasattr(module, field):
                setattr(module, field, value)
        
        # Special handling for tags - remove duplicates if provided
        if 'tags' in update_data and update_data['tags'] is not None:
            module.tags = list(set(update_data['tags']))
        
        module.updated_by = form.user_id
        
        await db.commit()
        await db.refresh(module)
        
        # Count deliverables
        deliv_result = await db.execute(
            select(func.count(MyTrialDeliverable.id)).where(
                MyTrialDeliverable.module_id == form.module_id
            )
        )
        deliverable_count = deliv_result.scalar() or 0
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Module updated successfully",
            data={
                "id": module.id,
                "trial_id": module.trial_id,
                "module_type": module.module_type.value if module.module_type else None,
                "module_name": module.module_name,
                "module_description": module.module_description,
                "status": module.status.value if module.status else None,
                "notes": module.notes,
                "tags": module.tags or [],
                "deliverable_count": deliverable_count,
                "created_at": module.created_at.isoformat() if module.created_at else None,
                "updated_at": module.updated_at.isoformat() if module.updated_at else None
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update module: {str(e)}",
            data=None
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update module: {str(e)}",
            data=None
        )


# Test function
async def test_update_module(db: AsyncSession):
    """Test module update"""
    form = UpdateModuleForm(
        module_id=1,
        module_name="Updated Module Name",
        module_description="Updated description",
        status="active",
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
