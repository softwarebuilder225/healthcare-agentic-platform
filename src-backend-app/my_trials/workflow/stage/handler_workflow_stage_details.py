import logging
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection, MyTrialStage
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import MyTrialUserStageAccess
from common.sqlalchemy_models.my_trials._main.enum import WorkflowStageType, WorkflowStatus, AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class GetWorkflowDetailsForm(BaseModel):
    """Request model for getting workflow details"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")

    user_id             : int = Field(..., description="User ID of the requester")
    org_id              : int = Field(..., description="Organization ID")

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
    stage_id: int
    workflow_id: int
    stage_name: str
    stage_type: str
    sequence_order: int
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
        # Verify the section exists
        section_query = select(MyTrialSection).where(
            MyTrialSection.id == form.section_id,
            MyTrialSection.deliverable_id == form.deliverable_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section not found",
                data=None
            )
        
        # Check if user has access to this section (at least VIEW level)
        checker = PermissionChecker(db)
        has_access, access_level = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=section.trial_id,
            module_id=section.module_id,
            deliverable_id=section.deliverable_id,
            section_id=form.section_id,
            required_level=AccessLevel.VIEW
        )
        
        if not has_access:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Access denied to this section",
                data=None
            )

        # Check if there's a current stage (status = IN_PROGRESS), if not set first stage as current
        try:
            # Check if there's already a current stage
            current_stage_check_query = select(MyTrialStage).where(
                MyTrialStage.deliverable_id == form.deliverable_id,
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.status == WorkflowStatus.IN_PROGRESS.value
            )
            
            current_stage_check_result = await db.execute(current_stage_check_query)
            existing_current_stage = current_stage_check_result.scalar_one_or_none()
            
            if not existing_current_stage:
                # No current stage exists, so set the first stage (by sequence_order) as current
                first_stage_query = select(MyTrialStage).where(
                    MyTrialStage.deliverable_id == form.deliverable_id,
                    MyTrialStage.section_id == form.section_id,
                    MyTrialStage.is_active == True
                ).order_by(MyTrialStage.sequence_order)
                
                first_stage_result = await db.execute(first_stage_query)
                first_stage = first_stage_result.first()
                
                if first_stage:
                    first_stage[0].status = WorkflowStatus.IN_PROGRESS.value
                    await db.commit()
                    logger.info(f"Set first workflow stage as current for section {form.section_id}")
                else:
                    logger.warning(f"No workflow stages found for section {form.section_id}")
            else:
                logger.info(f"Current stage already exists for section {form.section_id}")

        except Exception as workflow_error:
            logger.error(f"Error checking/setting current workflow stage: {str(workflow_error)}")


        # Get all workflow stages for this section with their user access details
        stages_query = select(MyTrialStage).where(
            MyTrialStage.deliverable_id == form.deliverable_id,
            MyTrialStage.section_id == form.section_id
        ).options(
            joinedload(MyTrialStage.stage_access)
        ).order_by(MyTrialStage.sequence_order)
        
        stages_result = await db.execute(stages_query)
        stages = stages_result.scalars().unique().all()
        
        if not stages:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No workflow stages found for this section",
                data=None
            )

        # Process workflow stages
        stage_details = []
        
        for stage in stages:
            # Get member IDs from stage_access relationship
            member_ids = [access.user_id for access in stage.stage_access if access.is_active]
            
            # Check if user is assigned to this stage
            user_is_assigned = form.user_id in member_ids
            
            # Determine if stage is current (status = IN_PROGRESS)
            is_current = stage.status == WorkflowStatus.IN_PROGRESS.value
            
            # Determine if stage is editable
            # Author stages are editable when current; other stages might have different rules
            is_editable = is_current and stage.stage_type == WorkflowStageType.AUTHOR.value
            
            stage_detail = WorkflowStageDetail(
                stage_id=stage.id,
                workflow_id=stage.workflow_id,
                stage_name=stage.stage_name,
                stage_type=stage.stage_type,
                sequence_order=stage.sequence_order,
                description=stage.stage_description,
                is_current=is_current,
                is_editable=is_editable,
                status=stage.status,
                member_ids=member_ids,
                user_is_assigned=user_is_assigned,
                min_approvers=stage.min_approvers,
                max_approvers=stage.max_approvers,
                can_skip=stage.can_skip,
                workflow_actions=stage.workflow_actions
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
    from common.utils.utils_test import test_handler
    
    # Test get workflow details
    request = GetWorkflowDetailsForm(
        user_id=1,
        org_id=1,
        deliverable_id=17,
        section_id=11
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print("Workflow details result:", result)