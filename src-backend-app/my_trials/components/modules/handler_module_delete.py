"""
Handler: Delete Module
Delete a module and its associated deliverables/sections
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialModule


class DeleteModuleForm(BaseModel):
    """Form for deleting a module"""
    module_id: int = Field(..., description="Module ID to delete")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: DeleteModuleForm, db: AsyncSession) -> StandardResponse:
    """
    Delete a module (will cascade to deliverables and sections)
    
    Args:
        form: Module deletion form data
        db: Database session
        
    Returns:
        StandardResponse confirming deletion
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
        
        # Delete module (cascade will handle related records)
        await db.delete(module)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Module deleted successfully",
            data={
                "deleted_module_id": form.module_id
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to delete module: {str(e)}",
            data=None
        )


# Test function
async def test_delete_module(db: AsyncSession):
    """Test module deletion"""
    form = DeleteModuleForm(
        module_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
