"""
Handler: List Stages
Get all stages for a section
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage


class ListWorkflowStagesForm(BaseModel):
    """Form for listing stages"""
    section_id:     int             = Field(..., description="Section ID to list stages for")
    user_id:        Optional[int]   = None
    org_id:         Optional[int]   = None


async def handler(form: ListWorkflowStagesForm, db: AsyncSession) -> StandardResponse:
    """
    Get all stages for a section ordered by sequence_order
    """
    try:
        result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id
            ).order_by(MyTrialStage.sequence_order)
        )
        stages = result.scalars().all()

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
                "is_required": stage.is_required,
                "can_skip": stage.can_skip,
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
            message=f"Retrieved {len(stage_list)} stages",
            data={
                "stages": stage_list,
                "total": len(stage_list)
            }
        )

    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to list stages: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = ListWorkflowStagesForm(
        section_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
