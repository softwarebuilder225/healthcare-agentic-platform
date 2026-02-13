"""
Handler: Create Deliverable
Create one or more deliverables for a module
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialModule
from common.sqlalchemy_models.my_trials._main.reference_tables import RefDeliverables
from common.sqlalchemy_models.my_trials._main.enum import DeliverableType


class DeliverableItem(BaseModel):
    """Single deliverable to create"""
    deliverable_uq_id: str = Field(..., description="Deliverable unique ID from RefDeliverables")
    name: Optional[str] = Field(None, min_length=1, max_length=255, description="Override deliverable name")
    description: Optional[str] = Field(None, description="Override deliverable description")


class CreateDeliverableForm(BaseModel):
    """Form for creating one or more deliverables"""
    trial_id: int = Field(..., description="Trial ID")
    module_id: int = Field(..., description="Module ID")
    deliverables: List[DeliverableItem] = Field(..., description="List of deliverables to create")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateDeliverableForm, db: AsyncSession) -> StandardResponse:
    """
    Create one or more deliverables for a module based on RefDeliverables definitions
    
    Args:
        form: Deliverable creation form data with list of deliverables
        db: Database session
        
    Returns:
        StandardResponse with list of created deliverables and any errors
    """
    created_deliverables = []
    errors = []
    
    try:
        # Verify module exists once
        module_result = await db.execute(
            select(MyTrialModule).where(
                MyTrialModule.id == form.module_id,
                MyTrialModule.trial_id == form.trial_id
            )
        )
        module = module_result.scalar_one_or_none()
        if not module:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Module {form.module_id} not found for trial {form.trial_id}",
                data=None
            )
        
        for deliv_item in form.deliverables:
            try:
                # Convert to DeliverableType enum
                try:
                    deliverable_type = DeliverableType(deliv_item.deliverable_uq_id)
                except ValueError:
                    errors.append({"deliverable_uq_id": deliv_item.deliverable_uq_id, "error": f"Invalid deliverable type: {deliv_item.deliverable_uq_id}"})
                    continue
                
                # Look up reference deliverable
                ref_deliv_result = await db.execute(
                    select(RefDeliverables).where(RefDeliverables.deliverable_uq_id == deliverable_type)
                )
                ref_deliv = ref_deliv_result.scalar_one_or_none()
                
                if not ref_deliv:
                    errors.append({"deliverable_uq_id": deliv_item.deliverable_uq_id, "error": f"Reference deliverable '{deliv_item.deliverable_uq_id}' not found"})
                    continue
                
                # Use provided values or fall back to reference defaults
                deliverable_name = deliv_item.name or ref_deliv.name
                deliverable_description = deliv_item.description or ref_deliv.description
                
                # Auto-assign sequence_order from ref sequence_order
                sequence_order = ref_deliv.sequence_order
                
                # Create deliverable
                deliverable = MyTrialDeliverable(
                    trial_id=form.trial_id,
                    module_id=form.module_id,
                    deliverable_type=deliverable_type,
                    deliverable_name=deliverable_name,
                    deliverable_description=deliverable_description,
                    stage=ref_deliv.stage,
                    category=ref_deliv.category,
                    sequence_order=sequence_order,
                    created_by=form.user_id
                )
                
                db.add(deliverable)
                await db.flush()  # Flush to get ID
                
                created_deliverables.append({
                    "id": deliverable.id,
                    "trial_id": deliverable.trial_id,
                    "module_id": deliverable.module_id,
                    "deliverable_type": deliverable.deliverable_type.value if deliverable.deliverable_type else None,
                    "deliverable_name": deliverable.deliverable_name,
                    "deliverable_description": deliverable.deliverable_description,
                    "stage": deliverable.stage,
                    "category": deliverable.category,
                    "sequence_order": deliverable.sequence_order
                })
                
            except Exception as e:
                errors.append({"deliverable_uq_id": deliv_item.deliverable_uq_id, "error": str(e)})
        
        # Commit all successful creates
        await db.commit()
        
        # Determine status
        if not created_deliverables and errors:
            status = ResponseStatus.ERROR
            message = f"Failed to create any deliverables. {len(errors)} errors occurred."
        elif created_deliverables and errors:
            status = ResponseStatus.SUCCESS
            message = f"Created {len(created_deliverables)} deliverable(s). {len(errors)} error(s) occurred."
        else:
            status = ResponseStatus.SUCCESS
            message = f"Successfully created {len(created_deliverables)} deliverable(s)"
        
        return StandardResponse(
            status=status,
            message=message,
            data={
                "created": created_deliverables,
                "errors": errors,
                "summary": {
                    "total_requested": len(form.deliverables),
                    "created": len(created_deliverables),
                    "failed": len(errors)
                }
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create deliverables: {str(e)}",
            data=None
        )


# Test function
async def test_create_deliverable(db: AsyncSession):
    """Test deliverable creation"""
    form = CreateDeliverableForm(
        trial_id=1,
        module_id=1,
        deliverables=[
            DeliverableItem(deliverable_uq_id="full_protocol"),
            DeliverableItem(deliverable_uq_id="informed_consent_form")
        ],
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
