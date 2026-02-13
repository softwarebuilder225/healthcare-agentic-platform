import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection
# TODO: Refactor to use MyTrialStage instead of deleted WorkflowStageInstance
# from common.sqlalchemy_models.my_trials._main.approval import WorkflowStageInstance

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateWorkflowStageInstanceForm(BaseModel):
    """Request model for updating workflow stage instance editability"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")
    workflow_stage_id   : int = Field(..., description="Workflow Stage ID")
    is_editable         : bool = Field(..., description="Whether the workflow stage should be editable")
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="User ID of the requester")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "user_id": 1,
                "deliverable_id": 4,
                "section_id": 5,
                "workflow_stage_id": 10,
                "is_editable": True
            }
        }
    }


async def handler(form: UpdateWorkflowStageInstanceForm, db: DBSession):
    try:
        # First verify deliverable exists and belongs to organization
        deliverable_query = select(MyTrialDeliverable).where(
            MyTrialDeliverable.id == form.deliverable_id,
            MyTrialDeliverable.org_id == form.org_id
        )
        deliverable_result = await db.execute(deliverable_query)
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found or access denied",
                data=None
            )

        # Find the section by ID and deliverable_id
        section_query = select(MyTrialSection).where(
            MyTrialSection.id == form.section_id,
            MyTrialSection.deliverable_id == form.deliverable_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section not found or access denied",
                data=None
            )
        
        # Find the workflow stage instance by deliverable_id, section_id, and workflow_stage_id
        workflow_stage_query = select(WorkflowStageInstance).where(
            WorkflowStageInstance.deliverable_id == form.deliverable_id,
            WorkflowStageInstance.section_id == form.section_id,
            WorkflowStageInstance.workflow_stage_id == form.workflow_stage_id
        )
        
        workflow_stage_result = await db.execute(workflow_stage_query)
        workflow_stage_instance = workflow_stage_result.scalar_one_or_none()
        
        if not workflow_stage_instance:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Workflow stage instance not found",
                data=None
            )
        
        # Update is_editable field
        workflow_stage_instance.is_editable = form.is_editable
        
        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Workflow stage instance editability updated successfully to {form.is_editable}.",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating workflow stage instance editability: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating workflow stage instance: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    from common.utils.utils_test import test_handler

    # Test update workflow stage instance
    request = UpdateWorkflowStageInstanceForm(
        org_id=1,
        user_id=55,
        deliverable_id=6,
        section_id=8,
        workflow_stage_id=2,
        is_editable=False
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update workflow stage editability result:", result)