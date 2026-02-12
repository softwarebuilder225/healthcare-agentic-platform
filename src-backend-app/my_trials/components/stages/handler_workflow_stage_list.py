"""
Handler: List Workflow Stages
Get all workflow stages for a section
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_workflow_stages import (
    MyTrialWorkflowStage,
    MyTrialWorkflowStageMember
)


class ListWorkflowStagesForm(BaseModel):
    """Form for listing workflow stages"""
    section_id: int = Field(..., description="Section ID to list stages for")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ListWorkflowStagesForm, db: AsyncSession) -> StandardResponse:
    """
    Get all workflow stages for a section (ordered by sequence)
    
    Args:
        form: List workflow stages form data
        db: Database session
        
    Returns:
        StandardResponse with list of workflow stages
    """
    try:
        # Get all workflow stages for the section
        result = await db.execute(
            select(MyTrialWorkflowStage).where(
                MyTrialWorkflowStage.section_id == form.section_id
            ).order_by(MyTrialWorkflowStage.sequence_order)
        )
        stages = result.scalars().all()
        
        # Build response with member counts
        stage_list = []
        for stage in stages:
            # Count assigned members
            member_result = await db.execute(
                select(func.count(MyTrialWorkflowStageMember.id)).where(
                    MyTrialWorkflowStageMember.stage_id == stage.id
                )
            )
            member_count = member_result.scalar() or 0
            
            stage_list.append({
                "id": stage.id,
                "section_id": stage.section_id,
                "name": stage.name,
                "sequence_order": stage.sequence_order,
                "is_editable": stage.is_editable,
                "status": stage.status,
                "description": stage.description,
                "assigned_member_count": member_count,
                "created_at": stage.created_at.isoformat() if stage.created_at else None,
                "updated_at": stage.updated_at.isoformat() if stage.updated_at else None
            })
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(stage_list)} workflow stages",
            data={
                "stages": stage_list,
                "total": len(stage_list)
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to list workflow stages: {str(e)}",
            data=None
        )


# Test function
async def test_list_workflow_stages(db: AsyncSession):
    """Test workflow stage listing"""
    form = ListWorkflowStagesForm(
        section_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
