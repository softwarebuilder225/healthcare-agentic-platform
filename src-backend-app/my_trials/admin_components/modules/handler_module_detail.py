"""
Handler: Get Module Detail
Get detailed information for a specific module
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialModule, MyTrialDeliverable


class ModuleDetailForm(BaseModel):
    """Form for getting module details"""
    module_id: int = Field(..., description="Module ID to retrieve")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ModuleDetailForm, db: AsyncSession) -> StandardResponse:
    """
    Get detailed information for a specific module
    
    Args:
        form: Module detail form data
        db: Database session
        
    Returns:
        StandardResponse with module details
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
        
        # Count deliverables
        deliv_result = await db.execute(
            select(func.count(MyTrialDeliverable.id)).where(
                MyTrialDeliverable.module_id == form.module_id
            )
        )
        deliverable_count = deliv_result.scalar() or 0
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Module retrieved successfully",
            data={
                "id": module.id,
                "trial_id": module.trial_id,
                "module_uq_id": module.module_uq_id.value if module.module_uq_id else None,
                "module_name": module.module_name,
                "module_description": module.module_description,
                "sequence_order": module.sequence_order,
                "deliverable_count": deliverable_count,
                "created_at": module.created_at.isoformat() if module.created_at else None,
                "updated_at": module.updated_at.isoformat() if module.updated_at else None
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get module details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = ModuleDetailForm(
        module_id=1,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
