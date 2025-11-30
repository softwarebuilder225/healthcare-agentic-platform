import logging
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import WorkflowStageInstance, WorkflowStage
from common.sqlalchemy_models.my_trials._general.enum import WorkflowStageType, WorkflowStatus

logger = logging.getLogger(__name__)


class GetWorkflowDetailsForm(BaseModel):
    """Request model for getting workflow details"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")

    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    org_id              : Optional[int] = Field(None, description="Organization ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "deliverable_id": 2,
                "section_id": 10
            }
        }
    }


class WorkflowStageDetail(BaseModel):
    """Individual workflow stage details"""
    stage_instance_id: int
    workflow_stage_id: int
    stage_name: str
    stage_type: str
    stage_order: int
    description: Optional[str] = None
    is_current: Optional[bool] = False
    is_editable: Optional[bool] = False
    status: str
    member_ids: List[int]
    user_is_assigned: bool  # Whether the requesting user is assigned to this stage
    min_approvers: Optional[int] = None
    max_approvers: Optional[int] = None
    can_skip: Optional[bool] = None
    workflow_actions: Optional[Dict[str, Any]] = None


class WorkflowDetailsResponse(BaseModel):
    """Response model for workflow details"""
    deliverable_id: int
    section_id: int
    workflow_stages: List[WorkflowStageDetail]


async def handler(form: GetWorkflowDetailsForm, db: DBSession):
    """
    Get workflow details for a protocol section
    Returns all stages with their details, highlighting which is current and editable
    """
    try:
        # Validate protocol exists and belongs to organization
        deliverable_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.id == form.deliverable_id,
            MyTrialsDeliverables.org_id == form.org_id
        )
        deliverable_result = await db.execute(deliverable_query)
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found or access denied",
                data=None
            )
        
        # Verify the protocol section exists and belongs to the protocol
        section_query = select(SectionList).where(
            SectionList.id == form.section_id,
            SectionList.deliverable_id == form.deliverable_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol section not found or access denied",
                data=None
            )

        # First check if there's a current stage, if not set author stage as current
        try:
            # Check if there's already a current stage
            current_stage_check_query = select(WorkflowStageInstance).where(
                WorkflowStageInstance.deliverable_id == form.deliverable_id,
                WorkflowStageInstance.section_id == form.section_id,
                WorkflowStageInstance.is_current == True
            )
            
            current_stage_check_result = await db.execute(current_stage_check_query)
            existing_current_stage = current_stage_check_result.scalar_one_or_none()
            
            if not existing_current_stage:
                # No current stage exists, so set author stage as current
                # First, set all workflow stage instances for this section to not current

                all_stages_query = select(WorkflowStageInstance).where(
                    WorkflowStageInstance.deliverable_id == form.deliverable_id,
                    WorkflowStageInstance.section_id == form.section_id
                )
                
                all_stages_result = await db.execute(all_stages_query)
                all_stage_instances = all_stages_result.scalars().all()
                
                for stage_instance in all_stage_instances:
                    stage_instance.is_current = False

                # Now find and set the author stage as current
                author_stage_query = select(WorkflowStageInstance).join(
                    WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
                ).where(
                    WorkflowStageInstance.deliverable_id == form.deliverable_id,
                    WorkflowStageInstance.section_id == form.section_id,
                    WorkflowStage.stage_type == WorkflowStageType.AUTHOR
                )
                
                author_stage_result = await db.execute(author_stage_query)
                author_stage_instance = author_stage_result.scalar_one_or_none()
                
                if author_stage_instance:
                    # Set the author stage as current
                    author_stage_instance.is_current = True
                    await db.commit()
                    logger.info(f"Set author workflow stage as current for section {form.section_id}")
                else:
                    logger.warning(f"No author workflow stage found for section {form.section_id}")
            else:
                logger.info(f"Current stage already exists for section {form.section_id}")

        except Exception as workflow_error:
            logger.error(f"Error checking/setting current workflow stage: {str(workflow_error)}")


        # Get all workflow stage instances for this section with their workflow stage details
        workflow_stages_query = select(WorkflowStageInstance, WorkflowStage).join(
            WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        ).where(
            WorkflowStageInstance.deliverable_id == form.deliverable_id,
            WorkflowStageInstance.section_id == form.section_id
        ).order_by(WorkflowStage.stage_order)
        
        workflow_stages_result = await db.execute(workflow_stages_query)
        workflow_stages = workflow_stages_result.all()
        
        if not workflow_stages:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No workflow stages found for this section",
                data=None
            )

        # Process workflow stages
        stage_details = []
        
        for stage_instance, workflow_stage in workflow_stages:
            # Check if user is assigned to this stage
            user_is_assigned = form.user_id in (stage_instance.member_ids or [])
            
            stage_detail = WorkflowStageDetail(
                stage_instance_id=stage_instance.id,
                workflow_stage_id=workflow_stage.id,
                stage_name=workflow_stage.stage_name,
                stage_type=workflow_stage.stage_type.value,
                stage_order=workflow_stage.stage_order,
                description=workflow_stage.description,
                is_current=stage_instance.is_current,
                is_editable=stage_instance.is_editable,
                status=stage_instance.status.value,
                member_ids=stage_instance.member_ids or [],
                user_is_assigned=user_is_assigned,
                min_approvers=workflow_stage.min_approvers,
                max_approvers=workflow_stage.max_approvers,
                can_skip=workflow_stage.can_skip,
                workflow_actions=workflow_stage.workflow_actions
            )
            
            stage_details.append(stage_detail)

        # Prepare response
        response = WorkflowDetailsResponse(
            deliverable_id=form.deliverable_id,
            section_id=form.section_id,
            workflow_stages=stage_details
        )

        logger.info(f"Retrieved {len(stage_details)} workflow stages for section {form.section_id}")

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Workflow details retrieved successfully for section {form.section_id}",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error retrieving workflow details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving workflow details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test get workflow details
    request = GetWorkflowDetailsForm(
        user_id=1,
        org_id=1,
        deliverable_id=2,
        section_id=14
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Workflow details result:", result)