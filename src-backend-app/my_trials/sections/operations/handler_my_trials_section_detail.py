import logging
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrialDeliverable, MyTrialSection, MyTrialSectionContext
)
# TODO: Refactor to use MyTrialStage instead of deleted WorkflowStageInstance
# from common.sqlalchemy_models.my_trials._main.approval import (
#     WorkflowStageInstance, WorkflowStage, WorkflowDefinition
# )

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SectionDetailForm(BaseModel):
    """Request model for retrieving deliverable section details"""
    user_id: int = Field(..., description="ID of the user requesting the details")
    org_id: int = Field(..., description="Organization ID")
    deliverable_id: int = Field(..., description="Deliverable ID")
    section_id: int = Field(..., description="Section ID to retrieve")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "deliverable_id": 789,
                "section_id": 101
            }
        }
    }


class SectionInfoDetail(BaseModel):
    """Model for section info details"""
    id: int
    info_type: str
    info_content: Optional[str] = None
    info_metadata: Optional[Dict[str, Any]] = None
    created_at: str
    updated_at: str

class WorkflowInstanceDetail(BaseModel):
    """Model for workflow instance details"""
    id: int
    workflow_stage_id: int
    stage_name: str
    stage_type: str
    stage_order: int
    member_ids: List[int]
    status: str
    is_required: bool
    can_skip: bool
    additional_metadata: Optional[Dict[str, Any]] = None
    created_at: str
    updated_at: str

class DeliverableSectionDetailResponse(BaseModel):
    """Response model for deliverable section details"""
    id: int
    deliverable_id: int
    section_type: str
    section_number: str
    title: str
    status: str
    tags: List[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Related information (flattened)
    additional_background: Optional[str] = None
    section_info: List[SectionInfoDetail] = []
    workflow_instances: List[WorkflowInstanceDetail] = []

async def handler(form: SectionDetailForm, db: DBSession):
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
        
        # Find the deliverable section with related info loaded
        section_query = select(MyTrialSection).where(
            MyTrialSection.id == form.section_id,
            MyTrialSection.deliverable_id == form.deliverable_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable section not found or access denied",
                data=None
            )
        
        # Get section info records
        info_query = select(MyTrialSectionContext).where(
            MyTrialSectionContext.section_id == form.section_id
        ).order_by(MyTrialSectionContext.created_at)
        
        info_result = await db.execute(info_query)
        section_infos = info_result.scalars().all()

        # TODO: Refactor to use MyTrialStage instead
        # Get workflow instances with stage details
        # workflow_query = select(WorkflowStageInstance, WorkflowStage).join(
        #     WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        # ).where(
        #     WorkflowStageInstance.section_id == form.section_id
        # ).order_by(WorkflowStage.stage_order, WorkflowStageInstance.created_at)
        # 
        # workflow_result = await db.execute(workflow_query)
        # workflow_data = workflow_result.all()
        workflow_data = []
        
        # Extract additional background (flattened)
        additional_background = None
        for info in section_infos:
            if info.info_type == "background":
                additional_background = info.info_content
                break
        
        # Prepare section info details
        section_info_details = []
        for info in section_infos:
            info_detail = SectionInfoDetail(
                id=info.id,
                info_type=info.info_type,
                info_content=info.info_content,
                info_metadata=info.info_metadata,
                created_at=info.created_at.isoformat(),
                updated_at=info.updated_at.isoformat()
            )
            section_info_details.append(info_detail)

        # TODO: Refactor to use MyTrialStage instead
        # Prepare workflow instance details
        workflow_instance_details = []
        # for instance, stage in workflow_data:
        #     workflow_detail = WorkflowInstanceDetail(
        #         id=instance.id,
        #         workflow_stage_id=instance.workflow_stage_id,
        #         stage_name=stage.stage_name,
        #         stage_type=stage.stage_type.value,
        #         stage_order=stage.stage_order,
        #         member_ids=instance.member_ids or [],
        #         status=instance.status.value,
        #         is_required=stage.is_required,
        #         can_skip=stage.can_skip,
        #         additional_metadata=instance.additional_metadata,
        #         created_at=instance.created_at.isoformat(),
        #         updated_at=instance.updated_at.isoformat()
        #     )
        #     workflow_instance_details.append(workflow_detail)
        
        # Prepare response
        response = DeliverableSectionDetailResponse(
            id=section.id,
            deliverable_id=section.deliverable_id,
            section_type=section.section_type.value,
            section_number=section.section_number,
            title=section.title,
            status=section.status.value,
            tags=section.tags or [],
            notes=section.notes,
            created_at=section.created_at.isoformat(),
            updated_at=section.updated_at.isoformat(),
            additional_background=additional_background,
            section_info=section_info_details,
            workflow_instances=workflow_instance_details
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable section details retrieved successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error retrieving deliverable section details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving deliverable section details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test detail by section ID
    request = SectionDetailForm(
        user_id=1,
        org_id=1,
        deliverable_id=4,
        section_id=8
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Detail by ID result:", result)