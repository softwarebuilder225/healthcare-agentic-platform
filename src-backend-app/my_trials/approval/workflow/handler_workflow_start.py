import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from datetime import datetime

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection
# TODO: Refactor to use MyTrialStage instead of deleted WorkflowStageInstance and WorkflowStage
from common.sqlalchemy_models.my_trials._main.approval import SectionContentVersion  # , WorkflowStageInstance, WorkflowStage
from common.sqlalchemy_models.my_trials._agent.chat import ConversationMessage, Conversation
from common.sqlalchemy_models.my_trials._main.enum import ContentVersionStatus, WorkflowStageType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class StartApprovalWorkflowForm(BaseModel):
    """Request model for starting an approval workflow"""
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID to copy content to")
    conversation_id : Optional[int] = Field(None, description="Conversation ID")
    message_id      : Optional[int] = Field(None, description="Message ID to copy content from")
    version_number  : Optional[float] = Field(None, description="Version number (auto-increment if not provided)")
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
    version_number: float  # Changed from int to float
    version_name: Optional[str] = None
    content: str
    is_current: bool
    status: str
    is_locked: bool
    locked_by: Optional[int] = None
    created_at: Optional[str] = None  # Made optional in case timestamps aren't available
    updated_at: Optional[str] = None  # Made optional in case timestamps aren't available

async def handler(form: StartApprovalWorkflowForm, db: DBSession):
    try:
        # First verify protocol exists and belongs to organization
        deliverable_query = select(MyTrialDeliverable).where(
            MyTrialDeliverable.id       == form.deliverable_id,
            MyTrialDeliverable.org_id   == form.org_id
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

        # If no version number provided, determine next version number
        if form.version_number is None:
            # Get highest version number for this section
            max_version_query = select(SectionContentVersion.version_number).where(
                SectionContentVersion.section_id == form.section_id
            ).order_by(SectionContentVersion.version_number.desc()).limit(1)
            
            max_version_result = await db.execute(max_version_query)
            max_version = max_version_result.scalar_one_or_none()
            
            # For float version numbers, increment by 1.0 or use 1.0 as starting version
            next_version_number = (max_version or 0.0) + 1.0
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

        # Determine content and version name based on whether conversation/message are provided
        content = ""
        version_name = form.version_name or f"Version {next_version_number}"
        
        if form.conversation_id is not None and form.message_id is not None:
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
            
            # Copy content from message
            content = message.content
            version_name = form.version_name or f"Copied from Message {form.message_id}"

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

        # Create new version with determined content
        # Note: Using is_locked=False instead of lock_status enum
        new_version = SectionContentVersion(
            section_id=form.section_id,
            version_number=next_version_number,
            version_name=version_name,
            content=content,
            is_current=form.set_as_current,
            status=content_status,
            is_locked=False,  # Changed from lock_status to is_locked boolean
            locked_by=None    # Can be set later when content is locked
        )
        
        db.add(new_version)
        
        # Commit changes
        await db.commit()
        
        # Refresh to get the ID
        await db.refresh(new_version)

        # Update workflow stage instance to set author stage as current
        try:
            # Find the workflow stage instance for AUTHOR stage type
            author_stage_query = select(WorkflowStageInstance).join(
                WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
            ).where(
                WorkflowStageInstance.deliverable_id == form.deliverable_id,
                WorkflowStageInstance.section_id == form.section_id,
                WorkflowStage.stage_type == WorkflowStageType.AUTHOR
            )
            
            author_stage_result = await db.execute(author_stage_query)
            author_stage_instance = author_stage_result.scalar_one_or_none()
            
            if author_stage_instance:
                # First, set all workflow stage instances for this section to not current
                all_stages_query = select(WorkflowStageInstance).where(
                    WorkflowStageInstance.deliverable_id == form.deliverable_id,
                    WorkflowStageInstance.section_id == form.section_id,
                    WorkflowStageInstance.is_current == True
                )
                
                all_stages_result = await db.execute(all_stages_query)
                current_stages = all_stages_result.scalars().all()
                
                for stage_instance in current_stages:
                    stage_instance.is_current = False
                
                # Set the author stage as current
                author_stage_instance.is_current = True
                
                # Commit the workflow stage changes
                await db.commit()
                
                logger.info(f"Set author workflow stage as current for section {form.section_id}")
            else:
                logger.warning(f"No author workflow stage found for section {form.section_id}")
                
        except Exception as workflow_error:
            logger.error(f"Error updating workflow stage instance: {str(workflow_error)}")


        # Prepare response - handle optional timestamp fields
        created_at_str = None
        updated_at_str = None
        
        # Check if the model has timestamp fields
        if hasattr(new_version, 'created_at') and new_version.created_at:
            created_at_str = new_version.created_at.isoformat()
        if hasattr(new_version, 'updated_at') and new_version.updated_at:
            updated_at_str = new_version.updated_at.isoformat()

        response = ContentResponse(
            id=new_version.id,
            section_id=new_version.section_id,
            deliverable_id=form.deliverable_id,
            version_number=new_version.version_number,
            version_name=new_version.version_name,
            content=new_version.content,
            is_current=new_version.is_current,
            status=new_version.status.value,
            is_locked=new_version.is_locked,
            locked_by=new_version.locked_by,
            created_at=created_at_str,
            updated_at=updated_at_str
        )

        # Determine success message based on whether content was copied or created empty
        if form.conversation_id is not None and form.message_id is not None:
            success_message = f"Content successfully copied from message {form.message_id} to section version {next_version_number}."
        else:
            success_message = f"New empty content version {next_version_number} created for section {form.section_id}."

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=success_message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error creating section content version: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error creating section content version: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test copy message to section content
    request = StartApprovalWorkflowForm(
        user_id=55,
        org_id=1,
        deliverable_id=1,
        section_id=1,
        # conversation_id=2,
        # message_id=57,
        # version_number=None,  # Auto-increment
        # version_name="Testing version",
        # status="draft",
        # set_as_current=True
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Copy message to section content result:", result)