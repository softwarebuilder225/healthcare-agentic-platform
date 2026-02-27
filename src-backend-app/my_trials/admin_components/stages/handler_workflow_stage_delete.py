"""
Handler: Delete Workflow Stages
Delete all stages for a workflow from a section (stages only exist as a group).
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage


class DeleteWorkflowStageForm(BaseModel):
    """Form for deleting all stages of a workflow from a section"""
    section_id:     int             = Field(..., description="Section ID")
    workflow_id:    int             = Field(..., description="Workflow ID — all stages for this workflow will be deleted")
    user_id:        Optional[int]   = None
    org_id:         Optional[int]   = None


async def handler(form: DeleteWorkflowStageForm, db: AsyncSession) -> StandardResponse:
    """
    Delete all stages for a workflow from a section.
    """
    try:
        # Verify at least one stage exists
        existing = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.workflow_id == form.workflow_id
            )
        )
        stages = existing.scalars().all()

        if not stages:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"No stages found for workflow {form.workflow_id} on section {form.section_id}",
                data=None
            )

        deleted_count = len(stages)

        await db.execute(
            delete(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.workflow_id == form.workflow_id
            )
        )
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Deleted {deleted_count} stages for workflow {form.workflow_id}",
            data={
                "section_id": form.section_id,
                "workflow_id": form.workflow_id,
                "deleted_count": deleted_count
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to delete workflow stages: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = DeleteWorkflowStageForm(
        section_id=1,
        workflow_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
