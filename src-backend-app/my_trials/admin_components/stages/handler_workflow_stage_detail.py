"""
Handler: Get Workflow Stage Detail
Get all stages for a specific workflow assigned to a section
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage


class WorkflowStageDetailForm(BaseModel):
    """Form for getting workflow stage details"""
    section_id:     int             = Field(..., description="Section ID")
    workflow_id:    int             = Field(..., description="Workflow ID to retrieve stages for")
    user_id:        Optional[int]   = None
    org_id:         Optional[int]   = None


async def handler(form: WorkflowStageDetailForm, db: AsyncSession) -> StandardResponse:
    """
    Get all stages for a specific workflow assigned to a section, ordered by sequence_order
    """
    try:
        result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.workflow_id == form.workflow_id
            ).order_by(MyTrialStage.sequence_order)
        )
        stages = result.scalars().all()

        if not stages:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"No stages found for workflow {form.workflow_id} on section {form.section_id}",
                data=None
            )

        stage_list = [
            {
                "id": stage.id,
                "trial_id": stage.trial_id,
                "module_id": stage.module_id,
                "deliverable_id": stage.deliverable_id,
                "workflow_id": stage.workflow_id,
                "section_id": stage.section_id,
                "stage_type": stage.stage_type,
                "stage_name": stage.stage_name,
                "stage_description": stage.stage_description,
                "sequence_order": stage.sequence_order,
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
                "created_at": stage.created_at.isoformat() if stage.created_at else None,
                "updated_at": stage.updated_at.isoformat() if stage.updated_at else None
            }
            for stage in stages
        ]

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(stage_list)} stages for workflow {form.workflow_id}",
            data={
                "section_id": form.section_id,
                "workflow_id": form.workflow_id,
                "stages": stage_list,
                "total": len(stage_list)
            }
        )

    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get workflow stage details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = WorkflowStageDetailForm(
        section_id=1,
        workflow_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
