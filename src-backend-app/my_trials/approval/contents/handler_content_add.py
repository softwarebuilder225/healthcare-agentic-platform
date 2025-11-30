import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import SectionContentVersion
from common.sqlalchemy_models.my_trials._general.chat import ConversationMessage, Conversation
from common.sqlalchemy_models.my_trials._general.enum import ContentVersionStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class CopyMessageToSectionForm(BaseModel):
    """Request model for copying conversation message content to section content"""
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID to copy content to")
    conversation_id : int = Field(..., description="Conversation ID")
    message_id      : int = Field(..., description="Message ID to copy content from")
    version_number  : Optional[int] = Field(None, description="Version number (auto-increment if not provided)")
    version_name    : Optional[str] = Field(None, description="Optional version name/label")
    status          : Optional[str] = Field("draft", description="Content status")
    set_as_current  : Optional[bool] = Field(True, description="Set this version as current")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "deliverable_id": 789,
                "section_id": 101,
                "conversation_id": 456,
                "message_id": 123,
                "version_number": None,  # Auto-increment
                "version_name": "AI Generated Content v1",
                "status": "draft",
                "set_as_current": True
            }
        }
    }

class ContentResponse(BaseModel):
    """Response model for added content details"""
    id: int
    section_id: int
    deliverable_id: int
    version_number: int
    version_name: Optional[str] = None
    content: str
    is_current: bool
    status: str
    lock_status: str
    locked_by: Optional[int] = None
    created_at: str
    updated_at: str

async def handler(form: CopyMessageToSectionForm, db: DBSession):
    try:
        # First verify protocol exists and belongs to organization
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

        # Verify conversation exists and belongs to the protocol section
        conversation_query = select(Conversation).where(
            Conversation.id == form.conversation_id,
            Conversation.deliverable_id == form.deliverable_id,
            Conversation.section_id == form.section_id
        )
        
        conversation_result = await db.execute(conversation_query)
        conversation = conversation_result.scalar_one_or_none()
        
        if not conversation:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Conversation not found or access denied",
                data=None
            )

        # Find the conversation message by ID and conversation_id
        message_query = select(ConversationMessage).where(
            ConversationMessage.id == form.message_id,
            ConversationMessage.conversation_id == form.conversation_id
        )
        
        message_result = await db.execute(message_query)
        message = message_result.scalar_one_or_none()
        
        if not message:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Conversation message not found or access denied",
                data=None
            )
        
        # If no version number provided, determine next version number
        if form.version_number is None:
            # Get highest version number for this section
            max_version_query = select(SectionContentVersion.version_number).where(
                SectionContentVersion.section_id == form.section_id
            ).order_by(SectionContentVersion.version_number.desc()).limit(1)
            
            max_version_result = await db.execute(max_version_query)
            max_version = max_version_result.scalar_one_or_none()
            
            next_version_number = (max_version or 0) + 1
        else:
            next_version_number = form.version_number
            
            # Check if version already exists
            existing_version_query = select(SectionContentVersion).where(
                SectionContentVersion.section_id == form.section_id,
                SectionContentVersion.version_number == next_version_number
            )
            existing_version_result = await db.execute(existing_version_query)
            existing_version = existing_version_result.scalar_one_or_none()
            
            if existing_version:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Version {next_version_number} already exists for this section",
                    data=None
                )
        
        # Parse status enum
        try:
            content_status = ContentVersionStatus(form.status)
        except ValueError:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid content status: {form.status}",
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

        # Create new version with copied content
        new_version = SectionContentVersion(
            section_id=form.section_id,
            version_number=next_version_number,
            version_name=form.version_name or f"Copied from Message {form.message_id}",
            content=message.content,  # Copy content from message
            is_current=form.set_as_current,
            status=content_status,
            is_locked=False,  # New versions are not locked by default
            locked_by=None  # No user locked this version
        )
        
        db.add(new_version)
        
        # Commit changes
        await db.commit()
        
        # Refresh to get the ID
        await db.refresh(new_version)

        # Prepare response
        response = ContentResponse(
            id=new_version.id,
            section_id=new_version.section_id,
            deliverable_id=form.deliverable_id,
            version_number=new_version.version_number,
            version_name=new_version.version_name,
            content=new_version.content,
            is_current=new_version.is_current,
            status=new_version.status.value,
            lock_status=new_version.lock_status.value,
            locked_by=new_version.locked_by,
            created_at=new_version.created_at.isoformat(),
            updated_at=new_version.updated_at.isoformat()
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Content successfully copied from message {form.message_id} to section version {next_version_number}.",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error copying message content to section: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error copying message content to section: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test copy message to section content
    request = CopyMessageToSectionForm(
        user_id=1,
        org_id=1,
        deliverable_id=4,
        section_id=1,
        conversation_id=2,
        message_id=57,
        version_number=None,  # Auto-increment
        version_name="Testing version",
        status="draft",
        set_as_current=False
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Copy message to section content result:", result)