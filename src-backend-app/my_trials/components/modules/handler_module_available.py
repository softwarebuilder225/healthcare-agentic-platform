"""
Handler: List Available Modules
Get all reference modules with indication of which are added to the trial
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial, MyTrialModule
from common.sqlalchemy_models.my_trials._main.reference_tables import RefModules
from common.sqlalchemy_models.my_trials._main.enum import ModuleType


class AvailableModulesForm(BaseModel):
    """Form for listing available modules"""
    trial_id: int = Field(..., description="Trial ID to check modules for")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


class AvailableModuleItem(BaseModel):
    """Individual module item"""
    module_uq_id: str
    name: str
    description: Optional[str] = None
    sequence_order: Optional[int] = None
    is_added: bool = Field(..., description="Whether this module is added to the trial")
    module_id: Optional[int] = Field(None, description="ID of the module if added")


async def handler(form: AvailableModulesForm, db: AsyncSession) -> StandardResponse:
    """
    Get all available modules from RefModules with indication of which are added to trial
    
    Args:
        form: Available modules form data
        db: Database session
        
    Returns:
        StandardResponse with available modules list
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
        
        # Get all reference modules
        ref_query = select(RefModules).order_by(
            RefModules.sequence_order,
            RefModules.name
        )
        
        ref_result = await db.execute(ref_query)
        ref_modules = ref_result.scalars().all()
        
        # Get existing modules for this trial
        existing_query = select(MyTrialModule).where(
            MyTrialModule.trial_id == form.trial_id
        )
        existing_result = await db.execute(existing_query)
        existing_modules = {m.module_type: m for m in existing_result.scalars().all()}
        
        # Build response with is_added flag
        available_modules = []
        for ref_module in ref_modules:
            # Convert string to enum for comparison
            try:
                module_type = ModuleType(ref_module.module_uq_id)
            except ValueError:
                # Skip if invalid module type
                continue
            
            is_added = module_type in existing_modules
            
            available_modules.append(
                AvailableModuleItem(
                    module_uq_id=ref_module.module_uq_id,
                    name=ref_module.name,
                    description=ref_module.description,
                    sequence_order=ref_module.sequence_order,
                    is_added=is_added,
                    module_id=existing_modules[module_type].id if is_added else None
                )
            )
        
        # Count statistics
        total_available = len(available_modules)
        total_added = sum(1 for m in available_modules if m.is_added)
        total_not_added = total_available - total_added
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {total_available} available module(s)",
            data={
                "trial_id": form.trial_id,
                "trial_uq_id": trial.trial_uq_id,
                "modules": [m.model_dump() for m in available_modules],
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
            message=f"Failed to retrieve available modules: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = AvailableModulesForm(
        trial_id=1,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
