"""
Handler: List Modules
Get all modules for a trial
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialModule, MyTrialDeliverable


class ListModulesForm(BaseModel):
    """Form for listing modules"""
    trial_id: int = Field(..., description="Trial ID to list modules for")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ListModulesForm, db: AsyncSession) -> StandardResponse:
    """
    Get all modules for a trial
    
    Args:
        form: List modules form data
        db: Database session
        
    Returns:
        StandardResponse with list of modules
    """
    try:
        # Get all modules for the trial
        result = await db.execute(
            select(MyTrialModule).where(
                MyTrialModule.trial_id == form.trial_id
            ).order_by(MyTrialModule.sequence_order.nullslast(), MyTrialModule.module_name)
        )
        modules = result.scalars().all()
        
        # Build response with deliverable counts
        module_list = []
        for module in modules:
            # Count deliverables
            deliv_result = await db.execute(
                select(func.count(MyTrialDeliverable.id)).where(
                    MyTrialDeliverable.module_id == module.id
                )
            )
            deliverable_count = deliv_result.scalar() or 0
            
            module_list.append({
                "id": module.id,
                "trial_id": module.trial_id,
                "module_uq_id": module.module_uq_id.value if module.module_uq_id else None,
                "module_name": module.module_name,
                "module_description": module.module_description,
                "sequence_order": module.sequence_order,
                "deliverable_count": deliverable_count,
                "created_at": module.created_at.isoformat() if module.created_at else None,
                "updated_at": module.updated_at.isoformat() if module.updated_at else None
            })
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(module_list)} modules",
            data={
                "modules": module_list,
                "total": len(module_list)
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to list modules: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = ListModulesForm(
        trial_id=1,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
