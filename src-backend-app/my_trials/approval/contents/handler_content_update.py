import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import SectionContentVersion
from common.sqlalchemy_models.my_trials._general.enum import ContentVersionStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateSectionContentForm(BaseModel):
    """Request model for updating section content"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID to update")
    content_version_id  : int = Field(..., description="Version number to update or create")
    content             : str = Field(..., description="Section content")

    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    org_id              : Optional[int] = Field(None, description="Organization ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "deliverable_id": 789,
                "section_id": 101,
                "content_version_id": 1,
                "content": "This is the updated section content with new requirements..."
            }
        }
    }


async def handler(form: UpdateSectionContentForm, db: DBSession):
    try:
        # First verify deliverable exists and belongs to organization
        deliverable_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.id       == form.deliverable_id,
            MyTrialsDeliverables.org_id   == form.org_id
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
        
        # Get existing version if it exists
        existing_version_query = select(SectionContentVersion).where(
            SectionContentVersion.section_id == form.section_id,
            SectionContentVersion.id == form.content_version_id
        )
        existing_version_result = await db.execute(existing_version_query)
        existing_version = existing_version_result.scalar_one_or_none()

        if not existing_version:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Content with id: {form.content_version_id} not found",
                data=None
            )
        
        # Check content locking status
        if existing_version.is_locked:
            # Content is locked - check if it's locked by the current user
            if existing_version.locked_by != form.user_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content is currently locked by another user and cannot be updated",
                    data=None
                )
            # If locked by current user, they can proceed with editing
            logger.info(f"User {form.user_id} is editing content they have locked")
        else:
            # Content is not locked - lock it for the current user
            existing_version.is_locked = True
            existing_version.locked_by = form.user_id
            logger.info(f"Locking content for user {form.user_id}")

        # Update existing version content
        existing_version.content = form.content
        
        # Commit changes
        await db.commit()
        
        # Refresh to get the updated data
        await db.refresh(existing_version)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Section content updated successfully for version {existing_version.version_number}.",
            data={
                "content_version_id": existing_version.id,
                "version_number": existing_version.version_number,
                "version_name": existing_version.version_name,
                "is_current": existing_version.is_current,
                "status": existing_version.status.value,
                "is_locked": existing_version.is_locked,
                "locked_by": existing_version.locked_by,
                "action": "updated"
            }
        )
        
    except Exception as e:
        logger.error(f"Error updating section content: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating section content: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test update section content
    request = UpdateSectionContentForm(
        user_id=1,
        org_id=1,
        deliverable_id=2,
        section_id=10,
        content_version_id=2,
        content="test content updated with new requirements...",
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update section content result:", result)