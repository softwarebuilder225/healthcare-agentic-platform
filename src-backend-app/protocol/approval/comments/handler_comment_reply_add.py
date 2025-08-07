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


class AddReplyCommentForm(BaseModel):
    """Request model for adding a reply to an existing comment"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    parent_comment_id   : int = Field(..., description="ID of the comment being replied to")
    user_id             : int = Field(..., description="ID of user making the reply")
    comment_text        : str = Field(..., description="Reply text content")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 789,
                "section_id": 101,
                "parent_comment_id": 15,
                "user_id": 42,
                "comment_text": "I agree, we should also consider the secondary endpoints in this analysis."
            }
        }
    }


async def handler(form: AddReplyCommentForm, db: DBSession):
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

        # Get the parent comment and validate it exists
        parent_comment_query = select(SectionContentComment).where(
            SectionContentComment.id == form.parent_comment_id
        )
        parent_comment_result = await db.execute(parent_comment_query)
        parent_comment = parent_comment_result.scalar_one_or_none()
        
        if not parent_comment:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Parent comment not found",
                data=None
            )

        # Verify the parent comment is not deleted
        if parent_comment.is_deleted:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Cannot reply to a deleted comment",
                data=None
            )

        # Get the content version to verify section relationship
        content_version_query = select(SectionContentVersion).where(
            SectionContentVersion.id == parent_comment.content_version_id,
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
    
        # Create new REPLY comment (matching your final schema exactly)
        reply_comment = SectionContentComment(
            content_version_id=parent_comment.content_version_id,
            commenter_id=form.user_id,
            comment_text=form.comment_text,
            content_reference=None,  # Replies typically don't have content references
            
            # Threading fields for REPLY comment
            parent_comment_id=form.parent_comment_id,           # Points to parent
            root_comment_id=parent_comment.root_comment_id,     # Points to thread root
            depth_level=parent_comment.depth_level + 1,        # One level deeper than parent
            thread_position=parent_comment.reply_count + 1,        # Next position in parent's replies
            reply_count=0,                                      # New reply has no replies yet
            
            # Status fields
            is_resolved=False,           # New replies start as unresolved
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
        
        db.add(reply_comment)
        
        # Update parent comment's reply count
        parent_comment.reply_count += 1
        
        # Commit changes
        await db.commit()
        
        # Refresh to get all updated data
        await db.refresh(reply_comment)
        await db.refresh(parent_comment)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Reply added successfully.",
            data={
                "comment_id": reply_comment.id,
                "content_version_id": reply_comment.content_version_id,
                "parent_comment_id": reply_comment.parent_comment_id,
                "root_comment_id": reply_comment.root_comment_id,
                "depth_level": reply_comment.depth_level,
                "thread_position": reply_comment.thread_position,
                "commenter_id": reply_comment.commenter_id,
                "comment_text": reply_comment.comment_text,
                "content_reference": reply_comment.content_reference,
                "reply_count": reply_comment.reply_count,
                "is_resolved": reply_comment.is_resolved,
                "resolution_note": reply_comment.resolution_note,
                "resolved_by": reply_comment.resolved_by,
                "resolved_at": reply_comment.resolved_at.isoformat() if reply_comment.resolved_at else None,
                "is_edited": reply_comment.is_edited,
                "edited_by": reply_comment.edited_by,
                "edited_at": reply_comment.edited_at.isoformat() if reply_comment.edited_at else None,
                "is_deleted": reply_comment.is_deleted,
                "created_at": reply_comment.created_at.isoformat() if hasattr(reply_comment, 'created_at') else None,
                "updated_at": reply_comment.updated_at.isoformat() if hasattr(reply_comment, 'updated_at') else None,
                
                # Additional info about the parent
                "parent_reply_count": parent_comment.reply_count,
                "thread_info": {
                    "root_comment_id": reply_comment.root_comment_id,
                    "total_depth": reply_comment.depth_level,
                    "is_nested_reply": reply_comment.depth_level > 1
                }
            }
        )
        
    except Exception as e:
        logger.error(f"Error adding reply comment: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding reply comment: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test add reply to existing comment
    request = AddReplyCommentForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        parent_comment_id=4,  # ID of existing comment to reply to
        user_id=8,
        comment_text="sure, I can provide more details on the methodology used for the primary endpoint.",
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add reply comment result:", result)