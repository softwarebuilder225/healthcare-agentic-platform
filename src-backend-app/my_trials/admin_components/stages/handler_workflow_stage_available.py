"""
Handler: Available Workflows
Get all available workflows from ref_stages grouped by workflow_id,
with is_added flag for whether a workflow is already assigned to the section.
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, distinct

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.reference_tables import RefStages


class AvailableWorkflowsForm(BaseModel):
    """Form for listing available workflows"""
    section_id: Optional[int] = Field(None, description="Optional section instance ID to check which workflow is already assigned")
    user_id:    Optional[int] = None
    org_id:     Optional[int] = None


async def handler(form: AvailableWorkflowsForm, db: AsyncSession) -> StandardResponse:
    """
    Get all available workflows from ref_stages grouped by workflow_id.
    If section_id is provided, flags which workflow is already assigned.
    """
    try:
        # Get all ref_stages ordered by workflow_id then sequence_order
        ref_result = await db.execute(
            select(RefStages).order_by(RefStages.workflow_id, RefStages.sequence_order)
        )
        ref_stages = ref_result.scalars().all()

        # Get assigned workflow_ids for this section if provided
        assigned_workflow_ids = set()
        if form.section_id is not None:
            assigned_result = await db.execute(
                select(distinct(MyTrialStage.workflow_id)).where(
                    MyTrialStage.section_id == form.section_id
                )
            )
            assigned_workflow_ids = {row[0] for row in assigned_result.all()}

        # Group ref_stages by workflow_id
        workflows: dict = {}
        for ref in ref_stages:
            wf_id = ref.workflow_id
            if wf_id not in workflows:
                workflows[wf_id] = {
                    "workflow_id": wf_id,
                    "is_added": wf_id in assigned_workflow_ids,
                    "stage_count": 0,
                    "stages": []
                }
            workflows[wf_id]["stages"].append({
                "stage_name": ref.stage_name,
                "stage_type": ref.stage_type.value if ref.stage_type else None,
                "sequence_order": ref.sequence_order,
                "description": ref.description,
                "is_editable": ref.is_editable,
                "needs_feedback": ref.needs_feedback,
                "needs_comment": ref.needs_comment,
                "needs_content": ref.needs_content,
                "is_skippable": ref.is_skippable,
                "min_approvers": ref.min_approvers,
                "max_approvers": ref.max_approvers,
            })
            workflows[wf_id]["stage_count"] += 1

        workflow_list = list(workflows.values())
        total_added = sum(1 for w in workflow_list if w["is_added"])

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(workflow_list)} available workflow(s)",
            data={
                "section_id": form.section_id,
                "workflows": workflow_list,
                "summary": {
                    "total_available": len(workflow_list),
                    "total_added": total_added,
                    "total_not_added": len(workflow_list) - total_added
                }
            }
        )

    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to retrieve available workflows: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AvailableWorkflowsForm(
        section_id=1,   # optional — omit to get all without is_added check
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
