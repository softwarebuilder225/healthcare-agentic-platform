import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import SectionList
from common.sqlalchemy_models.protocol.approval import SectionContentVersion
from common.sqlalchemy_models.protocol.enum import ContentVersionStatus, ContentLockStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateSectionContentForm(BaseModel):
    """Request model for updating section content"""
    user_id             : int = Field(..., description="User ID of the requester")
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID to update")
    content_version_id  : int = Field(..., description="Version number to update or create")
    content             : str = Field(..., description="Section content")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "protocol_id": 789,
                "section_id": 101,
                "content_version_id": 1,
                "content": "This is the updated section content with new requirements..."
            }
        }
    }


async def handler(form: UpdateSectionContentForm, db: DBSession):
    try:
        # First verify protocol exists and belongs to organization
        protocol_query = select(MyProtocol).where(
            MyProtocol.id       == form.protocol_id,
            MyProtocol.org_id   == form.org_id
        )
        protocol_result = await db.execute(protocol_query)
        protocol = protocol_result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        # Find the protocol section by ID and protocol_id
        section_query = select(SectionList).where(
            SectionList.id  == form.section_id,
            SectionList.protocol_id == form.protocol_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol section not found or access denied",
                data=None
            )
        

        # get existing version if it exists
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
        
        # Check if the specific version is locked (if it exists)
        if existing_version and existing_version.lock_status == ContentLockStatus.LOCKED:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Content with id: {form.content_version_id} is currently locked and cannot be updated",
                data=None
            )

        # Update existing version content
        existing_version.content = form.content
        
        # Commit changes
        await db.commit()
        
        # Refresh to get the ID
        await db.refresh(existing_version)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Section content updated successfully for version.",
            data={
                "content_version_id": existing_version.id,
                "version_number": existing_version.version_number,
                "version_name": existing_version.version_name,
                "is_current": existing_version.is_current,
                "status": existing_version.status.value,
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
        protocol_id=2,
        section_id=4,
        content_version_id=1,
        content="This is the updated section with latest content with new requirements and additional details for the clinical trial protocol. The content has been enhanced with more specific criteria and methodological improvements as per the comments by the reviewers",
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update section content result:", result)