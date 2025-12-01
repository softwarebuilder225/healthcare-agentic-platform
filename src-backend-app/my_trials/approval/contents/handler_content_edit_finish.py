import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import SectionContentVersion

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class FinishEditContentForm(BaseModel):
    """Request model for finishing content edit (triggered by Finish Edit button)"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to unlock")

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


class FinishEditResponse(BaseModel):
    """Response model for finish edit action"""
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
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


async def handler(form: FinishEditContentForm, db: DBSession):
    """
    Finish editing content - unlock the content for other users
    
    Logic:
    - Verify the user is the one who currently has the content locked
    - If yes, unlock the content (set is_locked=False, locked_by=None)
    - Return content details with updated lock status
    """
    try:
        # Verify protocol exists and belongs to organization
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
        
        # Check current lock status and user permissions
        current_is_locked = content_version.is_locked
        current_locked_by = content_version.locked_by
        
        if not current_is_locked:
            # Content is not locked - nothing to unlock
            message = "Content is not currently locked"
            status_code = ResponseStatus.SUCCESS
            
        elif current_locked_by != form.user_id:
            # Content is locked by a different user - deny access
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Content is locked by another user. Only the user who locked the content can finish editing.",
                data=None
            )
            
        else:
            # Content is locked by the requesting user - unlock it
            content_version.is_locked = False
            content_version.locked_by = None
            
            # Commit the unlock
            await db.commit()
            await db.refresh(content_version)
            
            message = "Content unlocked successfully. Other users can now edit this content."
            status_code = ResponseStatus.SUCCESS
            
            logger.info(f"Content {form.content_version_id} unlocked by user {form.user_id}")

        # Handle optional timestamp fields
        created_at_str = None
        updated_at_str = None
        
        if hasattr(content_version, 'created_at') and content_version.created_at:
            created_at_str = content_version.created_at.isoformat()
        if hasattr(content_version, 'updated_at') and content_version.updated_at:
            updated_at_str = content_version.updated_at.isoformat()

        # Prepare response with updated content details
        response = FinishEditResponse(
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
            can_edit=True,  # After unlocking, current user can edit again
            message=message,
            created_at=created_at_str,
            updated_at=updated_at_str
        )

        return StandardResponse(
            status=status_code,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error finishing content edit: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error finishing content edit: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test finish edit content
    request = FinishEditContentForm(
        user_id=1,
        org_id=1,
        deliverable_id=2,
        section_id=14,
        content_version_id=7
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Finish edit content result:", result)