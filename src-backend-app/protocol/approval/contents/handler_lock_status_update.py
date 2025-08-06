import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import ProtocolSections
from common.sqlalchemy_models.protocol.approval import (
    SectionContentVersion, 
    WorkflowStageInstance, 
    WorkflowStage,
    WorkflowDefinition
)
from common.sqlalchemy_models.protocol.enum import (
    ContentLockStatus, 
    WorkflowStageType
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class LockUnlockContentForm(BaseModel):
    """Request model for locking/unlocking section content"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to lock/unlock")
    user_id             : int = Field(..., description="User ID performing the action")
    lock_status         : str = Field(..., description="Lock status to set: 'locked', 'unlocked'")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 789,
                "section_id": 101,
                "content_version_id": 1,
                "user_id": 8,
                "lock_status": "locked"
            }
        }
    }


async def handler(form: LockUnlockContentForm, db: DBSession):
    try:
        # Ensure lock_status is properly converted to enum object
        if isinstance(form.lock_status, str):
            try:
                target_lock_status = ContentLockStatus(form.lock_status)
            except ValueError:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid lock status: {form.lock_status}. Valid options: {[e.value for e in ContentLockStatus]}",
                    data=None
                )
        else:
            target_lock_status = form.lock_status

        # Validate that user can only set LOCKED or UNLOCKED (not SYSTEM_LOCKED)
        if target_lock_status == ContentLockStatus.SYSTEM_LOCKED:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Cannot manually set system_locked status. Only 'locked' or 'unlocked' are allowed.",
                data=None
            )

        # First verify protocol exists and belongs to organization
        protocol_query = select(MyProtocol).where(
            MyProtocol.id == form.protocol_id,
            MyProtocol.org_id == form.org_id
        )
        protocol_result = await db.execute(protocol_query)
        protocol = protocol_result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        # Verify the protocol section exists and belongs to the protocol
        section_query = select(ProtocolSections).where(
            ProtocolSections.id == form.section_id,
            ProtocolSections.protocol_id == form.protocol_id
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
        
        # Check if user has permission (assigned to INITIAL_SUBMIT workflow stage for this section)
        workflow_permission_query = select(WorkflowStageInstance).join(
            WorkflowStage,
            WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        ).where(
            WorkflowStageInstance.section_id == form.section_id,
            WorkflowStageInstance.member_ids.contains([form.user_id]),  # Check if user_id is in member_ids array
            WorkflowStage.stage_type == WorkflowStageType.INITIAL_SUBMIT
        )
        
        workflow_permission_result = await db.execute(workflow_permission_query)
        workflow_assignment = workflow_permission_result.scalar_one_or_none()
        
        if not workflow_assignment:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Access denied. Only users assigned to 'initial_submit' workflow stage can lock/unlock content for this section.",
                data=None
            )

        # Check current lock status
        current_lock_status = content_version.lock_status

        # Check if target status is same as current
        if current_lock_status == target_lock_status:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Content is already {target_lock_status.value}",
                data={
                    "current_status": current_lock_status.value,
                    "locked_by": content_version.locked_by
                }
            )

        # Check if current status is SYSTEM_LOCKED
        if current_lock_status == ContentLockStatus.SYSTEM_LOCKED:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Content is system locked and cannot be manually changed",
                data={
                    "current_status": current_lock_status.value
                }
            )
        
        # Perform the requested status change
        if target_lock_status == ContentLockStatus.LOCKED:
            # Locking the content
            content_version.lock_status = ContentLockStatus.LOCKED
            content_version.locked_by = form.user_id
            action_performed = "locked"

        elif target_lock_status == ContentLockStatus.UNLOCKED:
            # Unlocking the content
            # Check if user can unlock (either they locked it, or they have permission)
            if content_version.locked_by and content_version.locked_by != form.user_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content was locked by user {content_version.locked_by}. Only the locking user or workflow administrators can unlock it.",
                    data={
                        "current_status": current_lock_status.value,
                        "locked_by": content_version.locked_by
                    }
                )
            
            content_version.lock_status = ContentLockStatus.UNLOCKED
            content_version.locked_by = form.user_id
            action_performed = "unlocked"
        
        # Commit changes
        await db.commit()
        
        # Refresh to get updated data
        await db.refresh(content_version)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Content {action_performed} successfully.",
            data={
                "content_version_id": content_version.id,
                "section_id": form.section_id,
                "new_lock_status": content_version.lock_status.value,
                "locked_by": content_version.locked_by,
                "action_performed": action_performed,
                "performed_by": form.user_id
            }
        )
        
    except Exception as e:
        logger.error(f"Error updating content lock status: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating content lock status: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test lock content
    lock_request = LockUnlockContentForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        content_version_id=1,
        user_id=8,
        lock_status="unlocked"
    )
    
    result = test_handler(handler, lock_request, stage='dev')
    print("result:", result)