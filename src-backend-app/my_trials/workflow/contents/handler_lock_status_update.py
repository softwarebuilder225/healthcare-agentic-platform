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
#     WorkflowStage,
#     WorkflowDefinition
# )
from common.sqlalchemy_models.my_trials._main.enum import WorkflowStageType
from common.utils.utils_user_details import _get_user_details

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class LockUnlockContentForm(BaseModel):
    """Request model for locking/unlocking section content"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to lock/unlock")
    action              : str = Field(..., description="Action to perform: 'lock' or 'unlock'")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="User ID performing the action")

    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    org_id              : Optional[int] = Field(None, description="Organization ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "deliverable_id": 789,
                "section_id": 101,
                "content_version_id": 1,
                "user_id": 8,
                "action": "lock"
            }
        }
    }


async def handler(form: LockUnlockContentForm, db: DBSession):
    try:
        # Validate action parameter
        if form.action.lower() not in ['lock', 'unlock']:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid action: {form.action}. Valid options: 'lock', 'unlock'",
                data=None
            )
        
        target_action = form.action.lower()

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
        #     WorkflowStageInstance.is_editable == True,
        #     WorkflowStageInstance.is_current == True  # Only editable stages can lock/unlock content
        # )
        # 
        # workflow_permission_result = await db.execute(workflow_permission_query)
        # workflow_assignment = workflow_permission_result.scalar_one_or_none()
        # 
        # if not workflow_assignment:
        #     return StandardResponse(
        #         status=ResponseStatus.ERROR,
        #         message="Access denied. Only users assigned to editable workflow stages can lock/unlock content for this section.",
        #         data=None
        #     )

        # Check current lock status
        current_is_locked = content_version.is_locked
        current_locked_by = content_version.locked_by
        user_details = await _get_user_details(db, [current_locked_by])

        user_info = user_details.get(current_locked_by, {
                "name": f"Unknown User ({current_locked_by})",
                "email": None,
                "profile_photo_thumbnail_url": None
        })

        # Perform the requested action
        if target_action == "lock":
            # Locking the content
            if current_is_locked:
                if current_locked_by == form.user_id:
                    return StandardResponse(
                        status=ResponseStatus.ERROR,
                        message="Content is already locked by you",
                        data={
                            "is_locked": current_is_locked,
                            "locked_by": current_locked_by
                        }
                    )
                else:
                    return StandardResponse(
                        status=ResponseStatus.ERROR,
                        message=f"Content is already locked by user {current_locked_by}",
                        data={
                            "is_locked": current_is_locked,
                            "locked_by": current_locked_by,
                            "user_info": user_info
                        }
                    )
            
            # Lock the content
            content_version.is_locked = True
            content_version.locked_by = form.user_id
            action_performed = "locked"

        elif target_action == "unlock":
            # Unlocking the content
            if not current_is_locked:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Content is already unlocked",
                    data={
                        "is_locked": current_is_locked,
                        "locked_by": current_locked_by
                    }
                )
            
            # Check if user can unlock (either they locked it, or they have permission)
            if current_locked_by and current_locked_by != form.user_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content was locked by user {current_locked_by}. Only the locking user can unlock it.",
                    data={
                        "is_locked": current_is_locked,
                        "locked_by": current_locked_by,
                        "user_info": user_info
                    }
                )
            
            # Unlock the content
            content_version.is_locked = False
            content_version.locked_by = None  # Clear the locked_by field when unlocking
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
                "is_locked": content_version.is_locked,
                "locked_by": content_version.locked_by,
                "user_info": user_info,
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
    os.environ['TYPE'] = 'website'
    from common.utils.utils_test import test_handler
    
    # Test lock content
    lock_request = LockUnlockContentForm(
        org_id=1,
        deliverable_id=6,
        section_id=8,
        content_version_id=113,
        user_id=33,
        action="unlock"
    )
    
    result = test_handler(handler, lock_request, stage='dev')
    print("result:", result)