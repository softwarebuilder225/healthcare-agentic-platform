import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import ProtocolSections
from common.sqlalchemy_models.protocol.approval import SectionContentVersion
from common.sqlalchemy_models.protocol.enum import ContentVersionStatus, ContentLockStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateSectionContentForm(BaseModel):
    """Request model for updating section content"""
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")
    protocol_id     : int = Field(..., description="Protocol ID")
    section_id      : int = Field(..., description="Section ID to update")
    version_number  : int = Field(..., description="Version number to update or create")
    content         : str = Field(..., description="Section content")
    version_name    : Optional[str] = Field(None, description="Optional version name/label")
    status          : Optional[str] = Field(None, description="Content status")
    set_as_current  : Optional[bool] = Field(None, description="Set this version as current")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "protocol_id": 789,
                "section_id": 101,
                "version_number": 1,
                "content": "This is the updated section content with new requirements...",
                "version_name": "Updated Draft v2",
                "status": "draft",
                "set_as_current": True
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
        section_query = select(ProtocolSections).where(
            ProtocolSections.id  == form.section_id,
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
        

        # Check if version already exists for this section
        existing_version_query = select(SectionContentVersion).where(
            SectionContentVersion.section_id == form.section_id,
            SectionContentVersion.version_number == form.version_number
        )
        existing_version_result = await db.execute(existing_version_query)
        existing_version = existing_version_result.scalar_one_or_none()
        
        # Check if the specific version is locked (if it exists)
        if existing_version and existing_version.lock_status == ContentLockStatus.LOCKED:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Version {form.version_number} is currently locked and cannot be updated",
                data=None
            )

        # If setting as current, update existing current versions
        if form.set_as_current:
            # Mark existing current versions as not current
            existing_current_query = select(SectionContentVersion).where(
                SectionContentVersion.section_id == form.section_id,
                SectionContentVersion.is_current == True
            )
            existing_current_result = await db.execute(existing_current_query)
            existing_current_versions = existing_current_result.scalars().all()
            
            for version in existing_current_versions:
                version.is_current = False

        is_update = False
        version_to_work_with = None

        if existing_version:
            # UPDATE existing version
            existing_version.content = form.content

            if form.version_name is not None:
                existing_version.version_name = form.version_name or existing_version.version_name or f"Version {form.version_number}"
            
            if form.status is not None:
                # Ensure status is properly converted to enum object
                if isinstance(form.status, str):
                    try:
                        content_status = ContentVersionStatus(form.status)
                    except ValueError:
                        raise Exception(f"Invalid Section type: {form.status}")
                else:
                    content_status = form.status

                existing_version.status = content_status

            if form.set_as_current is not None:
                 existing_version.is_current = form.set_as_current            
           
            # Keep existing lock status unless it's unlocked
            if existing_version.lock_status != ContentLockStatus.LOCKED:
                existing_version.lock_status = ContentLockStatus.UNLOCKED
            
            version_to_work_with = existing_version
            is_update = True
            
        else:
            # CREATE new version
            new_version = SectionContentVersion(
                section_id=form.section_id,
                version_number=form.version_number,
                version_name=form.version_name or f"Version {form.version_number}",
                content=form.content,
                is_current=form.set_as_current,
                status=content_status,
                lock_status=ContentLockStatus.UNLOCKED
            )
            
            db.add(new_version)
            version_to_work_with = new_version
            is_update = False
        
        # Commit changes
        await db.commit()
        
        # Refresh to get the ID
        await db.refresh(version_to_work_with)
        
        action = "updated" if is_update else "created"
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Section content {action} successfully for version {form.version_number}.",
            data={
                "content_version_id": version_to_work_with.id,
                "version_number": form.version_number,
                "version_name": version_to_work_with.version_name,
                "is_current": version_to_work_with.is_current,
                "status": version_to_work_with.status.value,
                "action": action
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
        protocol_id=4,
        section_id=1,
        version_number=1,
        content="This is the updated section with latest content with new requirements and additional details for the clinical trial protocol. The content has been enhanced with more specific criteria and methodological improvements as per the comments by the reviewers",
        version_name="Updated Draft v5",
        status="draft",
        set_as_current=True
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update section content result:", result)