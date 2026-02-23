import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection
from common.sqlalchemy_models.my_trials._main.approval import (
    SectionContentVersion
)
# TODO: Refactor to use MyTrialStage instead of deleted WorkflowStageInstance
# from common.sqlalchemy_models.my_trials._main.approval import (
#     WorkflowStageInstance, 
#     WorkflowStage
# )
from common.sqlalchemy_models.my_trials._main.enum import WorkflowStageType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class StartEditContentForm(BaseModel):
    """Request model for starting to edit section content (triggered by Edit button)"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to edit")

    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    org_id              : Optional[int] = Field(None, description="Organization ID")


    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "deliverable_id": 2,
                "section_id": 10,
                "content_version_id": 2
            }
        }
    }


class StartEditResponse(BaseModel):
    """Response model for start edit action"""
    content_version_id: int
    section_id: int
    deliverable_id: int
    version_number: float
    version_name: Optional[str] = None
    content: str
    is_current: bool
    status: str
    is_locked: bool
    locked_by: Optional[int] = None
    can_edit: bool
    message: str


async def handler(form: StartEditContentForm, db: DBSession):
    try:
        # First verify protocol exists and belongs to organization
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

        # Verify the content version exists and belongs to the section
        content_version_query = select(SectionContentVersion).where(
            SectionContentVersion.id == form.content_version_id,
            SectionContentVersion.section_id == form.section_id
        )
        
        content_version_result = await db.execute(content_version_query)
        content_version = content_version_result.scalar_one_or_none()
        
        if not content_version:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Content version not found or access denied",
                data=None
            )
        
        # TODO: Refactor to use MyTrialStage for permission check
        # Check if user has permission (assigned to an editable workflow stage for this section)
        # workflow_permission_query = select(WorkflowStageInstance).join(
        #     WorkflowStage,
        #     WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        # ).where(
        #     WorkflowStageInstance.section_id == form.section_id,
        #     WorkflowStageInstance.member_ids.contains([form.user_id]),  # Check if user_id is in member_ids array
        #     WorkflowStageInstance.is_current == True,   # Only current stage assignments
        #     WorkflowStageInstance.is_editable == True  # Only editable stages can edit content
        # )
        # 
        # workflow_permission_result = await db.execute(workflow_permission_query)
        # workflow_assignment = workflow_permission_result.scalar_one_or_none()
        # 
        # if not workflow_assignment:
        #     return StandardResponse(
        #         status=ResponseStatus.ERROR,
        #         message="Access denied. Only users assigned to editable workflow stages can edit content for this section.",
        #         data=None
        #     )

        # Check current lock status
        current_is_locked = content_version.is_locked
        current_locked_by = content_version.locked_by
        
        can_edit = False
        message = ""
        status_code = ResponseStatus.ERROR

        if not current_is_locked:
            # Content is unlocked - lock it for the user
            content_version.is_locked = True
            content_version.locked_by = form.user_id
            can_edit = True
            message = "Content locked successfully. You can now edit this content."
            status_code = ResponseStatus.SUCCESS
            
            # Commit the lock
            await db.commit()
            await db.refresh(content_version)
            
            logger.info(f"Content {form.content_version_id} locked for editing by user {form.user_id}")
            
        elif current_locked_by == form.user_id:
            # Content is already locked by the same user - allow editing
            can_edit = True
            message = "Content is already locked by you. You can continue editing."
            status_code = ResponseStatus.SUCCESS
            
        else:
            # Content is locked by another user - deny access
            can_edit = False
            message = f"Content is currently locked by another user and cannot be edited at this time."
            status_code = ResponseStatus.ERROR

        # Prepare response
        response = StartEditResponse(
            content_version_id=content_version.id,
            section_id=content_version.section_id,
            deliverable_id=form.deliverable_id,
            version_number=content_version.version_number,
            version_name=content_version.version_name,
            content=content_version.content,
            is_current=content_version.is_current,
            status=content_version.status.value,
            is_locked=content_version.is_locked,
            locked_by=content_version.locked_by,
            can_edit=can_edit,
            message=message
        )

        return StandardResponse(
            status=status_code,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error starting content edit: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error starting content edit: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test start edit content
    request = StartEditContentForm(
        user_id=1,
        org_id=1,
        deliverable_id=2,
        section_id=14,
        content_version_id=7
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Start edit content result:", result)