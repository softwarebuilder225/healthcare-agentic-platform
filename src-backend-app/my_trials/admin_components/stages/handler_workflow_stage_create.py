"""
Handler: Create Workflow Stages
Add all stages for a workflow to a section. Stages only exist as part of a
workflow group — selecting a workflow_id creates all its ref_stages at once.
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage, MyTrialSection
from common.sqlalchemy_models.my_trials._main.reference_tables import RefStages


class CreateWorkflowStageForm(BaseModel):
    """Form for creating all stages for a workflow on a section"""
    section_id:     int             = Field(..., description="Section ID to assign the workflow to")
    trial_id:       int             = Field(..., description="Trial ID")
    module_id:      int             = Field(..., description="Module ID")
    deliverable_id: int             = Field(..., description="Deliverable ID")
    workflow_id:    int             = Field(..., description="Workflow ID — all ref_stages for this workflow will be created")
    user_id:        Optional[int]   = None
    org_id:         Optional[int]   = None


async def handler(form: CreateWorkflowStageForm, db: AsyncSession) -> StandardResponse:
    """
    Create all stages for a workflow on a section.
    Looks up ref_stages by workflow_id and bulk-creates MyTrialStage records.
    """
    try:
        # Check if any stages already exist on this section (a section can only have one workflow)
        existing = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id
            )
        )
        if existing.scalars().first():
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Section {form.section_id} already has a workflow assigned. Remove existing stages before assigning a new workflow.",
                data=None
            )

        # Look up all ref_stages for this workflow, ordered by sequence
        ref_result = await db.execute(
            select(RefStages).where(
                RefStages.workflow_id == form.workflow_id
            ).order_by(RefStages.sequence_order)
        )
        ref_stages = ref_result.scalars().all()

        if not ref_stages:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"No reference stages found for workflow {form.workflow_id}",
                data=None
            )

        # Bulk-create all stages for the workflow; mark the first as current
        created_stages = []
        for idx, ref in enumerate(ref_stages):
            stage = MyTrialStage(
                trial_id=form.trial_id,
                module_id=form.module_id,
                deliverable_id=form.deliverable_id,
                section_id=form.section_id,
                workflow_id=form.workflow_id,
                stage_type=ref.stage_type,
                stage_name=ref.stage_name,
                stage_description=ref.description,
                sequence_order=ref.sequence_order,
                is_current=(idx == 0),
                is_editable=ref.is_editable,
                needs_feedback=ref.needs_feedback,
                needs_comment=ref.needs_comment,
                needs_content=ref.needs_content,
                is_skippable=ref.is_skippable,
                min_approvers=ref.min_approvers,
                max_approvers=ref.max_approvers,
                workflow_actions=ref.workflow_actions or {},
                status="active",
                created_by=form.user_id
            )
            db.add(stage)
            await db.flush()
            created_stages.append({
                "id": stage.id,
                "workflow_id": stage.workflow_id,
                "stage_type": stage.stage_type.value if stage.stage_type else None,
                "stage_name": stage.stage_name,
                "sequence_order": stage.sequence_order,
                "is_current": stage.is_current,
                "is_editable": stage.is_editable,
                "needs_feedback": stage.needs_feedback,
                "needs_comment": stage.needs_comment,
                "needs_content": stage.needs_content,
                "is_skippable": stage.is_skippable,
                "min_approvers": stage.min_approvers,
                "max_approvers": stage.max_approvers,
                "workflow_actions": stage.workflow_actions or {},
            })

        await db.commit()

        # Update the section's workflow_id and workflow_type to match what was just created
        section_result = await db.execute(
            select(MyTrialSection).where(MyTrialSection.id == form.section_id)
        )
        section = section_result.scalars().first()
        if section:
            section.workflow_id = form.workflow_id
            section.workflow_type = ref_stages[0].workflow_type
            await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Created {len(created_stages)} stages for workflow {form.workflow_id}",
            data={
                "section_id": form.section_id,
                "workflow_id": form.workflow_id,
                "stages": created_stages,
                "total": len(created_stages)
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create workflow stages: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = CreateWorkflowStageForm(
        trial_id=1,
        module_id=1,
        deliverable_id=29,
        section_id=59,
        workflow_id=2,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
