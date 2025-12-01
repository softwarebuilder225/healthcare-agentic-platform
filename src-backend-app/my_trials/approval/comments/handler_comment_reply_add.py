import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import SectionContentComment, SectionContentVersion, SectionCommentAnchor

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddReplyCommentForm(BaseModel):
    """Request model for adding a reply to an existing comment"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")
    parent_comment_id   : int = Field(..., description="ID of the comment being replied to")
    comment_text        : str = Field(..., description="Reply text content")

    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the reply")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "deliverable_id": 789,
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

        # Get the parent comment and its anchor data
        parent_query = select(SectionContentComment, SectionCommentAnchor).join(
            SectionCommentAnchor, SectionContentComment.id == SectionCommentAnchor.comment_id
        ).where(
            SectionContentComment.id == form.parent_comment_id
        )
        parent_result = await db.execute(parent_query)
        parent_row = parent_result.first()
        
        if not parent_row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Parent comment not found",
                data=None
            )
        
        parent_comment, parent_anchor = parent_row

        # Verify the parent comment is not deleted
        if parent_comment.is_deleted:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Cannot reply to a deleted comment",
                data=None
            )

        # Get the content version to verify section relationship
        content_version_query = select(SectionContentVersion).where(
            SectionContentVersion.id == parent_anchor.content_version_id,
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
    
        # Create new REPLY comment
        reply_comment = SectionContentComment(
            commenter_id=form.user_id,
            comment_text=form.comment_text,
            comment_type=parent_comment.comment_type,  # Inherit comment_type from parent
            
            # Threading fields for REPLY comment
            parent_comment_id=form.parent_comment_id,           # Points to parent
            root_comment_id=parent_comment.root_comment_id,     # Points to thread root
            depth_level=parent_comment.depth_level + 1,        # One level deeper than parent
            thread_position=parent_comment.reply_count + 1,    # Next position in parent's replies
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
        await db.flush()  # Flush to get the ID
        
        # Create anchor entry for the reply (maintains unified architecture)
        reply_anchor = SectionCommentAnchor(
            comment_id=reply_comment.id,
            content_version_id=parent_anchor.content_version_id,  # Same content version as parent
            absolute_start=None,  # Replies don't have their own position
            absolute_end=None,    # Replies don't have their own position  
            highlighted_text=None,  # No separate highlighted text
            content_reference={},  # Empty content reference for replies
            status='reply',  # Special status indicating this is a reply anchor
            confidence_score=None
        )
        
        db.add(reply_anchor)
        
        # Update parent comment's reply count
        parent_comment.reply_count += 1
        
        # Commit changes
        await db.commit()
        
        # Refresh to get all updated data
        await db.refresh(reply_comment)
        await db.refresh(reply_anchor)
        await db.refresh(parent_comment)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Reply added successfully.",
            data={
                "comment_id": reply_comment.id,
                "comment_type": reply_comment.comment_type.value,
                "parent_comment_id": reply_comment.parent_comment_id,
                "root_comment_id": reply_comment.root_comment_id,
                "depth_level": reply_comment.depth_level,
                "thread_position": reply_comment.thread_position,
                "commenter_id": reply_comment.commenter_id,
                "comment_text": reply_comment.comment_text,
                "reply_count": reply_comment.reply_count,
                "is_resolved": reply_comment.is_resolved,
                "resolution_note": reply_comment.resolution_note,
                "resolved_by": reply_comment.resolved_by,
                "resolved_at": reply_comment.resolved_at.isoformat() if reply_comment.resolved_at else None,
                "is_edited": reply_comment.is_edited,
                "edited_by": reply_comment.edited_by,
                "edited_at": reply_comment.edited_at.isoformat() if reply_comment.edited_at else None,
                "is_deleted": reply_comment.is_deleted,
                "anchor_data": {
                    "anchor_id": reply_anchor.id,
                    "content_version_id": reply_anchor.content_version_id,
                    "absolute_start": reply_anchor.absolute_start,
                    "absolute_end": reply_anchor.absolute_end,
                    "highlighted_text": reply_anchor.highlighted_text,
                    "content_reference": reply_anchor.content_reference,
                    "status": reply_anchor.status,
                    "confidence_score": reply_anchor.confidence_score
                },
                "created_at": reply_comment.created_at.isoformat() if hasattr(reply_comment, 'created_at') and reply_comment.created_at else None,
                "updated_at": reply_comment.updated_at.isoformat() if hasattr(reply_comment, 'updated_at') and reply_comment.updated_at else None,
                
                # Additional info about the parent and thread
                "parent_reply_count": parent_comment.reply_count,
                "thread_info": {
                    "root_comment_id": reply_comment.root_comment_id,
                    "total_depth": reply_comment.depth_level,
                    "is_nested_reply": reply_comment.depth_level > 1,
                    "inherited_from_parent": {
                        "comment_type": parent_comment.comment_type.value,
                        "content_version_id": parent_anchor.content_version_id
                    }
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
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test add reply to existing comment
    request = AddReplyCommentForm(
        org_id=1,
        deliverable_id=1,
        section_id=1,
        parent_comment_id=3,  # ID of existing comment to reply to
        user_id=55,
        comment_text="sure, I can provide more details on the methodology used for the primary endpoint.",
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add reply comment result:", result)