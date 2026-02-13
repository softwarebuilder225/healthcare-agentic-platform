"""
Handler: Assign Workflow to Section
Assign a workflow definition to a section and create workflow stage instances
"""

import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
# TODO: Refactor to use MyTrialStage and RefStages instead
# from common.sqlalchemy_models.my_trials._main.approval import (
#     WorkflowDefinition, 
#     WorkflowStage, 
#     WorkflowStageInstance,
#     WorkflowStatus
# )

logger = logging.getLogger(__name__)


class AssignSectionWorkflowForm(BaseModel):
    """Form for assigning a workflow to a section"""
    section_id: int = Field(..., description="Section ID to assign workflow to")
    workflow_definition_id: int = Field(..., description="Workflow definition ID to assign")
    user_id: Optional[int] = None
    org_id: Optional[int] = None
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "section_id": 1,
                "workflow_definition_id": 1,
                "user_id": 123,
                "org_id": 456
            }
        }
    }


async def handler(form: AssignSectionWorkflowForm, db: AsyncSession) -> StandardResponse:
    """
    Assign a workflow definition to a section and create workflow stage instances
    
    Steps:
    1. Verify section exists and get deliverable_id
    2. Verify workflow definition exists and is active
    3. Get all workflow stages for the definition
    4. Delete existing WorkflowStageInstance records for this section
    5. Create new WorkflowStageInstance records for each workflow stage
    
    Args:
        form: Workflow assignment form data
        db: Database session
        
    Returns:
        StandardResponse with created workflow stage instances
    """
    try:
        # Step 1: Verify section exists
        section_result = await db.execute(
            select(MyTrialSection).where(
                MyTrialSection.id == form.section_id
            )
        )
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section not found",
                data=None
            )
        
        # Step 2: Verify workflow definition exists and is active
        workflow_result = await db.execute(
            select(WorkflowDefinition).where(
                WorkflowDefinition.id == form.workflow_definition_id,
                WorkflowDefinition.is_active == True
            )
        )
        workflow = workflow_result.scalar_one_or_none()
        
        if not workflow:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Workflow definition with ID {form.workflow_definition_id} not found or not active",
                data=None
            )
        
        # Step 3: Get workflow stages for the workflow definition
        stages_result = await db.execute(
            select(WorkflowStage).where(
                WorkflowStage.workflow_definition_id == form.workflow_definition_id
            ).order_by(WorkflowStage.stage_order)
        )
        workflow_stages = stages_result.scalars().all()
        
        if not workflow_stages:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"No workflow stages found for workflow definition {form.workflow_definition_id}",
                data=None
            )
        
        # Step 4: Delete existing WorkflowStageInstance records for this section
        delete_stmt = delete(WorkflowStageInstance).where(
            WorkflowStageInstance.section_id == form.section_id
        )
        delete_result = await db.execute(delete_stmt)
        deleted_count = delete_result.rowcount
        
        logger.info(f"Deleted {deleted_count} existing workflow stage instances for section {form.section_id}")
        
        # Step 5: Create new WorkflowStageInstance records for each workflow stage
        created_instances = []
        for stage in workflow_stages:
            new_instance = WorkflowStageInstance(
                deliverable_id=section.deliverable_id,
                section_id=form.section_id,
                workflow_stage_id=stage.id,
                member_ids=[],  # Empty initially, can be assigned later
                status=WorkflowStatus.NOT_STARTED,
                is_current=False,  # Will be set by workflow logic
                is_editable=False,  # Initially not editable
                org_id=form.org_id
            )
            db.add(new_instance)
            created_instances.append({
                "workflow_stage_id": stage.id,
                "stage_name": stage.stage_name,
                "stage_type": stage.stage_type.value if stage.stage_type else None,
                "stage_order": stage.stage_order,
                "status": WorkflowStatus.NOT_STARTED.value
            })
        
        # Commit all changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Workflow assigned successfully. Deleted {deleted_count} old instances, created {len(created_instances)} new instances.",
            data={
                "section_id": section.id,
                "section_name": section.section_name,
                "section_type": section.section_type.value if section.section_type else None,
                "deliverable_id": section.deliverable_id,
                "workflow_definition_id": workflow.id,
                "workflow_name": workflow.name,
                "workflow_type": workflow.workflow_type.value if workflow.workflow_type else None,
                "instances_deleted": deleted_count,
                "instances_created": len(created_instances),
                "stage_instances": created_instances
            }
        )
        
    except Exception as e:
        logger.error(f"Error assigning workflow to section: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error assigning workflow to section: {str(e)}",
            data=None
        )


# Test function
async def test_assign_workflow(db: AsyncSession):
    """Test workflow assignment to section"""
    form = AssignSectionWorkflowForm(
        section_id=1,
        workflow_definition_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
