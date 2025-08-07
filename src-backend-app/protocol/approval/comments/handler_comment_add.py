import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import ProtocolSections
from common.sqlalchemy_models.protocol.approval import SectionContentComment, SectionContentVersion

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddSectionCommentForm(BaseModel):
    """Request model for adding a new root-level section content comment"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to comment on")
    user_id             : int = Field(..., description="ID of user making the comment")
    comment_text        : str = Field(..., description="Comment text content")
    content_reference   : Optional[Dict[str, Any]] = Field(None, description="Reference to specific content position for inline comments")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 789,
                "section_id": 101,
                "content_version_id": 15,
                "user_id": 42,
                "comment_text": "This section needs more detail on the primary endpoint measurement.",
                "content_reference": {
                    "start_pos": 150,
                    "end_pos": 200,
                    "text": "primary endpoint"
                }
            }
        }
    }


async def handler(form: AddSectionCommentForm, db: DBSession):
    try:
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
    
        # Create new ROOT comment with threading support
        new_comment = SectionContentComment(
            content_version_id=form.content_version_id,
            commenter_id=form.user_id,
            comment_text=form.comment_text,
            content_reference=form.content_reference,
            
            # Threading fields for ROOT comment
            parent_comment_id=None,      # Root comment has no parent
            root_comment_id=None,        # Will be set to self after flush
            depth_level=0,               # Root comment is at depth 0
            thread_position=0,           # First position in thread
            reply_count=0,               # New comment has no replies yet
            
            # Status fields
            is_resolved=False,           # New comments start as unresolved
            resolution_note=None,
            resolved_by=None,
            resolved_at=None,
            
            # Engagement/Edit tracking fields
            is_edited=False,             # Not edited initially
            edited_by=None,              # No editor initially
            edited_at=None,
            
            # Soft delete fields
            is_deleted=False,            # Not deleted
            deleted_by=None,
            deleted_at=None,
            
            # Metadata for future extensibility
            additional_metadata={}       # Empty metadata initially
        )
        
        db.add(new_comment)
        await db.flush()  # Flush to get the ID
        
        # Set root_comment_id to self for root comments
        new_comment.root_comment_id = new_comment.id
        
        # Commit changes
        await db.commit()
        
        # Refresh to get all updated data
        await db.refresh(new_comment)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Root comment added successfully.",
            data={
                "comment_id": new_comment.id,
                "content_version_id": new_comment.content_version_id,
                "parent_comment_id": new_comment.parent_comment_id,
                "root_comment_id": new_comment.root_comment_id,
                "depth_level": new_comment.depth_level,
                "thread_position": new_comment.thread_position,
                "commenter_id": new_comment.commenter_id,
                "comment_text": new_comment.comment_text,
                "content_reference": new_comment.content_reference,
                "reply_count": new_comment.reply_count,
                "is_resolved": new_comment.is_resolved,
                "resolution_note": new_comment.resolution_note,
                "resolved_by": new_comment.resolved_by,
                "resolved_at": new_comment.resolved_at.isoformat() if new_comment.resolved_at else None,
                "is_edited": new_comment.is_edited,
                "edited_by": new_comment.edited_by,
                "edited_at": new_comment.edited_at.isoformat() if new_comment.edited_at else None,
                "is_deleted": new_comment.is_deleted,
                "created_at": new_comment.created_at.isoformat() if hasattr(new_comment, 'created_at') else None,
                "updated_at": new_comment.updated_at.isoformat() if hasattr(new_comment, 'updated_at') else None
            }
        )
        
    except Exception as e:
        logger.error(f"Error adding section comment: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding section comment: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test add new root comment
    request = AddSectionCommentForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        content_version_id=1,
        user_id=9,
        comment_text="This section needs more detail on the primary endpoint measurement methodology.",
        # content_reference={
        #     "start_pos": 150,
        #     "end_pos": 200,
        #     "text": "primary endpoint"
        # }
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add root comment result:", result)