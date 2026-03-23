"""
Handler: Create Module
Create one or more modules for a trial
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialModule
from common.sqlalchemy_models.my_trials._main.reference_tables import RefModules
from common.sqlalchemy_models.my_trials._main.enum import ModuleType


class CreateModuleForm(BaseModel):
    """Form for creating one or more modules"""
    trial_id: int = Field(..., description="Trial ID to add the module to")
    modules: List[str] = Field(..., description="List of module_uq_id strings to create")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateModuleForm, db: AsyncSession) -> StandardResponse:
    """
    Create one or more modules for a trial based on RefModules definitions
    All modules must be valid or none will be created.
    
    Args:
        form: Module creation form data with list of modules
        db: Database session
        
    Returns:
        StandardResponse with list of created modules or error
    """
    created_modules = []
    
    try:
        for module_uq_id in form.modules:
            # Look up reference module using string
            ref_module_result = await db.execute(
                select(RefModules).where(RefModules.module_uq_id == module_uq_id)
            )
            ref_module = ref_module_result.scalar_one_or_none()
            
            if not ref_module:
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Reference module '{module_uq_id}' not found",
                    data=None
                )
            
            # Convert module_uq_id to ModuleType enum for storage
            try:
                module_uq_id_enum = ModuleType(module_uq_id)
            except ValueError:
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid module type: {module_uq_id}",
                    data=None
                )
            
            # Use values from reference module
            module_name = ref_module.name
            module_description = ref_module.description
            sequence_order = ref_module.sequence_order
            
            # Check if module already exists for this trial
            existing_check = await db.execute(
                select(MyTrialModule).where(
                    MyTrialModule.trial_id == form.trial_id,
                    MyTrialModule.module_uq_id == module_uq_id_enum
                )
            )
            if existing_check.scalar_one_or_none():
                await db.rollback()
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Module '{module_name}' already exists for this trial",
                    data=None
                )
            
            # Create module
            module = MyTrialModule(
                trial_id=form.trial_id,
                module_uq_id=module_uq_id_enum,
                module_name=module_name,
                module_description=module_description,
                sequence_order=sequence_order,
                created_by=form.user_id
            )
            
            db.add(module)
            await db.flush()  # Flush to get ID
            
            created_modules.append({
                "id": module.id,
                "trial_id": module.trial_id,
                "module_uq_id": module.module_uq_id.value if module.module_uq_id else None,
                "module_name": module.module_name,
                "module_description": module.module_description
            })
        
        # Commit all successful creates
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Successfully created {len(created_modules)} module(s)",
            data=created_modules
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create modules: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = CreateModuleForm(
        trial_id=2,
        modules=[
            "kscribe",
            "site_selection",
            "pre_screening"
        ],
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
