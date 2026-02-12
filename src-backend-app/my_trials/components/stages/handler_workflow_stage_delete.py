"""
Handler: Delete Workflow Stage
Delete a workflow stage and its member assignments
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_workflow_stages import MyTrialWorkflowStage


class DeleteWorkflowStageForm(BaseModel):
    """Form for deleting a workflow stage"""
    stage_id: int = Field(..., description="Workflow stage ID to delete")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: DeleteWorkflowStageForm, db: AsyncSession) -> StandardResponse:
    """
    Delete a workflow stage (will cascade to member assignments)
    
    Args:
        form: Workflow stage deletion form data
        db: Database session
        
    Returns:
        StandardResponse confirming deletion
    """
    try:
        # Get workflow stage
        result = await db.execute(
            select(MyTrialWorkflowStage).where(
                MyTrialWorkflowStage.id == form.stage_id
            )
        )
        stage = result.scalar_one_or_none()
        
        if not stage:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Workflow stage not found",
                data=None
            )
        
        # Delete workflow stage (cascade will handle related records)
        await db.delete(stage)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Workflow stage deleted successfully",
            data={
                "deleted_stage_id": form.stage_id
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to delete workflow stage: {str(e)}",
            data=None
        )


# Test function
async def test_delete_workflow_stage(db: AsyncSession):
    """Test workflow stage deletion"""
    form = DeleteWorkflowStageForm(
        stage_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
