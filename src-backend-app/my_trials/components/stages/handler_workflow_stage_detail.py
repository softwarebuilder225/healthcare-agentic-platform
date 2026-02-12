"""
Handler: Get Workflow Stage Detail
Get detailed information for a specific workflow stage
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_workflow_stages import (
    MyTrialWorkflowStage,
    MyTrialWorkflowStageMember
)


class WorkflowStageDetailForm(BaseModel):
    """Form for getting workflow stage details"""
    stage_id: int = Field(..., description="Workflow stage ID to retrieve")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: WorkflowStageDetailForm, db: AsyncSession) -> StandardResponse:
    """
    Get detailed information for a specific workflow stage
    
    Args:
        form: Workflow stage detail form data
        db: Database session
        
    Returns:
        StandardResponse with workflow stage details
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
        
        # Count assigned members
        member_result = await db.execute(
            select(func.count(MyTrialWorkflowStageMember.id)).where(
                MyTrialWorkflowStageMember.stage_id == form.stage_id
            )
        )
        member_count = member_result.scalar() or 0
        
        # Get list of assigned members
        members_result = await db.execute(
            select(MyTrialWorkflowStageMember).where(
                MyTrialWorkflowStageMember.stage_id == form.stage_id
            )
        )
        members = members_result.scalars().all()
        
        member_list = [
            {
                "id": member.id,
                "user_id": member.user_id,
                "team_id": member.team_id,
                "org_id": member.org_id,
                "assigned_at": member.assigned_at.isoformat() if member.assigned_at else None
            }
            for member in members
        ]
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Workflow stage retrieved successfully",
            data={
                "id": stage.id,
                "section_id": stage.section_id,
                "name": stage.name,
                "sequence_order": stage.sequence_order,
                "is_editable": stage.is_editable,
                "status": stage.status,
                "description": stage.description,
                "assigned_member_count": member_count,
                "assigned_members": member_list,
                "created_at": stage.created_at.isoformat() if stage.created_at else None,
                "updated_at": stage.updated_at.isoformat() if stage.updated_at else None
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get workflow stage details: {str(e)}",
            data=None
        )


# Test function
async def test_get_workflow_stage_detail(db: AsyncSession):
    """Test workflow stage detail retrieval"""
    form = WorkflowStageDetailForm(
        stage_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
