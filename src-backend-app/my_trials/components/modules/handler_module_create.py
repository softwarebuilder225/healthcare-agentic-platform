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


class ModuleItem(BaseModel):
    """Single module to create"""
    module_uq_id: str = Field(..., description="Module unique ID from RefModules")
    name: Optional[str] = Field(None, min_length=1, max_length=255, description="Override module name")
    description: Optional[str] = Field(None, description="Override module description")


class CreateModuleForm(BaseModel):
    """Form for creating one or more modules"""
    trial_id: int = Field(..., description="Trial ID to add the module to")
    modules: List[ModuleItem] = Field(..., description="List of modules to create")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateModuleForm, db: AsyncSession) -> StandardResponse:
    """
    Create one or more modules for a trial based on RefModules definitions
    
    Args:
        form: Module creation form data with list of modules
        db: Database session
        
    Returns:
        StandardResponse with list of created modules and any errors
    """
    created_modules = []
    errors = []
    
    try:
        for module_item in form.modules:
            try:
                # Look up reference module
                ref_module_result = await db.execute(
                    select(RefModules).where(RefModules.module_uq_id == module_item.module_uq_id)
                )
                ref_module = ref_module_result.scalar_one_or_none()
                
                if not ref_module:
                    errors.append({"module_uq_id": module_item.module_uq_id, "error": f"Reference module '{module_item.module_uq_id}' not found"})
                    continue
                
                # Use provided values or fall back to reference defaults
                module_name = module_item.name or ref_module.name
                module_description = module_item.description or ref_module.description
                
                # Convert module_uq_id to ModuleType enum
                try:
                    module_type = ModuleType(module_item.module_uq_id)
                except ValueError:
                    errors.append({"module_uq_id": module_item.module_uq_id, "error": f"Invalid module type: {module_item.module_uq_id}"})
                    continue
                
                # Check if module already exists for this trial
                existing_check = await db.execute(
                    select(MyTrialModule).where(
                        MyTrialModule.trial_id == form.trial_id,
                        MyTrialModule.module_type == module_type
                    )
                )
                if existing_check.scalar_one_or_none():
                    errors.append({"module_uq_id": module_item.module_uq_id, "error": f"Module '{module_name}' already exists for this trial"})
                    continue
                
                # Create module
                module = MyTrialModule(
                    trial_id=form.trial_id,
                    module_type=module_type,
                    module_name=module_name,
                    module_description=module_description,
                    created_by=form.user_id
                )
                
                db.add(module)
                await db.flush()  # Flush to get ID
                
                created_modules.append({
                    "id": module.id,
                    "trial_id": module.trial_id,
                    "module_type": module.module_type.value if module.module_type else None,
                    "module_name": module.module_name,
                    "module_description": module.module_description
                })
                
            except Exception as e:
                errors.append({"module_uq_id": module_item.module_uq_id, "error": str(e)})
        
        # Commit all successful creates
        await db.commit()
        
        # Determine status
        if not created_modules and errors:
            status = ResponseStatus.ERROR
            message = f"Failed to create any modules. {len(errors)} errors occurred."
        elif created_modules and errors:
            status = ResponseStatus.SUCCESS
            message = f"Created {len(created_modules)} module(s). {len(errors)} error(s) occurred."
        else:
            status = ResponseStatus.SUCCESS
            message = f"Successfully created {len(created_modules)} module(s)"
        
        return StandardResponse(
            status=status,
            message=message,
            data={
                "created": created_modules,
                "errors": errors,
                "summary": {
                    "total_requested": len(form.modules),
                    "created": len(created_modules),
                    "failed": len(errors)
                }
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create modules: {str(e)}",
            data=None
        )


# Test function
async def test_create_module(db: AsyncSession):
    """Test module creation"""
    form = CreateModuleForm(
        trial_id=1,
        modules=[
            ModuleItem(module_uq_id="regulatory_documents"),
            ModuleItem(module_uq_id="site_selection")
        ],
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
