"""
Handler: Update Workflow Stage
Update an existing workflow stage
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import MyTrialUserStageAccess


class UpdateWorkflowStageForm(BaseModel):
    """Form for updating a workflow stage"""
    stage_id: int = Field(..., description="Workflow stage ID to update")
    stage_name: Optional[str] = Field(None, min_length=1, max_length=255, description="Stage name")
    stage_description: Optional[str] = Field(None, description="Stage description")
    stage_type: Optional[str] = Field(None, description="Stage type")
    is_active: Optional[bool] = Field(None, description="Whether stage is active")
    status: Optional[str] = Field(None, description="Stage status")
    is_editable: Optional[bool] = Field(None, description="Whether this stage allows editing content")
    needs_feedback: Optional[bool] = Field(None, description="Whether this stage requires feedback")
    needs_comment: Optional[bool] = Field(None, description="Whether this stage requires a comment")
    needs_content: Optional[bool] = Field(None, description="Whether this stage requires content")
    is_skippable: Optional[bool] = Field(None, description="Whether this stage can be skipped")
    min_approvers: Optional[int] = Field(None, ge=1, description="Minimum number of approvers")
    max_approvers: Optional[int] = Field(None, ge=1, description="Maximum number of approvers")
    workflow_actions: Optional[dict] = Field(None, description="Workflow actions configuration")
    notes: Optional[str] = Field(None, description="Stage notes")
    tags: Optional[List[str]] = Field(None, description="Stage tags")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: UpdateWorkflowStageForm, db: AsyncSession) -> StandardResponse:
    """
    Update an existing workflow stage - only updates fields that were explicitly provided
    
    Args:
        form: Workflow stage update form data
        db: Database session
        
    Returns:
        StandardResponse with updated workflow stage data
    """
    try:
        # Get workflow stage
        result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.id == form.stage_id
            )
        )
        stage = result.scalar_one_or_none()
        
        if not stage:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Workflow stage not found",
                data=None
            )
        
        # Get only fields that were explicitly set (allows null values)
        update_data = form.model_dump(exclude_unset=True, exclude={'stage_id', 'user_id', 'org_id'})
        
        # Update fields dynamically
        for field, value in update_data.items():
            if hasattr(stage, field):
                setattr(stage, field, value)
        
        # Special handling for tags - remove duplicates if provided
        if 'tags' in update_data and update_data['tags'] is not None:
            stage.tags = list(set(update_data['tags']))
        
        stage.updated_by = form.user_id
        
        await db.commit()
        await db.refresh(stage)
        
        # Count assigned members
        member_result = await db.execute(
            select(func.count(MyTrialUserStageAccess.id)).where(
                MyTrialUserStageAccess.stage_id == form.stage_id
            )
        )
        member_count = member_result.scalar() or 0
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Workflow stage updated successfully",
            data={
                "id": stage.id,
                "section_id": stage.section_id,
                "stage_name": stage.stage_name,
                "stage_description": stage.stage_description,
                "stage_type": stage.stage_type,
                "is_active": stage.is_active,
                "status": stage.status,
                "is_editable": stage.is_editable,
                "needs_feedback": stage.needs_feedback,
                "needs_comment": stage.needs_comment,
                "needs_content": stage.needs_content,
                "is_skippable": stage.is_skippable,
                "min_approvers": stage.min_approvers,
                "max_approvers": stage.max_approvers,
                "workflow_actions": stage.workflow_actions or {},
                "notes": stage.notes,
                "tags": stage.tags or [],
                "assigned_member_count": member_count,
                "created_at": stage.created_at.isoformat() if stage.created_at else None,
                "updated_at": stage.updated_at.isoformat() if stage.updated_at else None
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update workflow stage: {str(e)}",
            data=None
        )
        

if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = UpdateWorkflowStageForm(
        stage_id=1,
        stage_description="Updated description",
        status="active",
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
