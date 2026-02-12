"""
Handler: Create Workflow Stage
Create a new workflow stage for a section
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_workflow_stages import MyTrialWorkflowStage


class CreateWorkflowStageForm(BaseModel):
    """Form for creating a new workflow stage"""
    section_id: int = Field(..., description="Section ID to add stage to")
    name: str = Field(..., min_length=1, max_length=255, description="Stage name")
    sequence_order: int = Field(..., description="Order in the workflow")
    is_editable: bool = Field(True, description="Whether content can be edited in this stage")
    description: Optional[str] = Field(None, description="Stage description")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateWorkflowStageForm, db: AsyncSession) -> StandardResponse:
    """
    Create a new workflow stage for a section
    
    Args:
        form: Workflow stage creation form data
        db: Database session
        
    Returns:
        StandardResponse with created workflow stage data
    """
    try:
        # Create workflow stage
        stage = MyTrialWorkflowStage(
            section_id=form.section_id,
            name=form.name,
            sequence_order=form.sequence_order,
            is_editable=form.is_editable,
            description=form.description,
            status="active",
            created_by_user_id=form.user_id
        )
        
        db.add(stage)
        await db.commit()
        await db.refresh(stage)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Workflow stage created successfully",
            data={
                "id": stage.id,
                "section_id": stage.section_id,
                "name": stage.name,
                "sequence_order": stage.sequence_order,
                "is_editable": stage.is_editable,
                "status": stage.status,
                "description": stage.description,
                "created_at": stage.created_at.isoformat() if stage.created_at else None,
                "updated_at": stage.updated_at.isoformat() if stage.updated_at else None
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create workflow stage: {str(e)}",
            data=None
        )


# Test function
async def test_create_workflow_stage(db: AsyncSession):
    """Test workflow stage creation"""
    form = CreateWorkflowStageForm(
        section_id=1,
        name="Draft",
        sequence_order=1,
        is_editable=True,
        description="Initial draft stage",
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
