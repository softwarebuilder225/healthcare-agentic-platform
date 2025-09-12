import logging
from pydantic import BaseModel, Field
from sqlalchemy import select
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import SectionList
from common.sqlalchemy_models.protocol.approval import SectionContentComment, SectionContentVersion, SectionCommentAnchor

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSectionCommentForm(BaseModel):
    """Request model for deleting (soft delete) a section content comment"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to comment on")
    user_id             : int = Field(..., description="User ID")
    comment_id          : int = Field(..., description="Comment ID to delete")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 789,
                "section_id": 101,
                "content_version_id": 15,
                "user_id": 42,
                "comment_id": 123
            }
        }
    }


async def soft_delete_comment_and_replies(db: DBSession, comment: SectionContentComment, deleter_id: int) -> int:
    """
    Recursively soft delete a comment and all its replies
    Returns the number of comments deleted
    """
    deleted_count = 0
    
    # Get all direct replies to this comment
    replies_query = select(SectionContentComment).where(
        SectionContentComment.parent_comment_id == comment.id,
        SectionContentComment.is_deleted == False
    )
    replies_result = await db.execute(replies_query)
    replies = replies_result.scalars().all()
    
    # Recursively delete all replies first
    for reply in replies:
        deleted_count += await soft_delete_comment_and_replies(db, reply, deleter_id)
    
    # Now soft delete this comment
    if not comment.is_deleted:
        comment.is_deleted = True
        comment.deleted_by = deleter_id
        comment.deleted_at = datetime.now(timezone.utc)
        comment.comment_text = "[Comment deleted]"
        deleted_count += 1
        
        # Also soft delete the anchor entry for this comment
        anchor_query = select(SectionCommentAnchor).where(
            SectionCommentAnchor.comment_id == comment.id
        )
        anchor_result = await db.execute(anchor_query)
        anchors = anchor_result.scalars().all()
        
        for anchor in anchors:
            # Mark anchor as deleted by updating status
            anchor.status = 'deleted'
    
    return deleted_count


async def handler(form: DeleteSectionCommentForm, db: DBSession):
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
        section_query = select(SectionList).where(
            SectionList.id == form.section_id,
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

        # Find the comment to delete through anchor table
        comment_query = select(SectionContentComment, SectionCommentAnchor).join(
            SectionCommentAnchor, SectionContentComment.id == SectionCommentAnchor.comment_id
        ).where(
            SectionContentComment.id == form.comment_id,
            SectionCommentAnchor.content_version_id == form.content_version_id
        )
        
        comment_result = await db.execute(comment_query)
        result_row = comment_result.first()

        if not result_row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Comment not found",
                data=None
            )
        
        comment, anchor = result_row

        # Check if comment is already deleted
        if comment.is_deleted:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Comment is already deleted",
                data=None
            )

        # Permission check: Only original commenter can delete their comment
        if comment.commenter_id != form.user_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Only the original commenter can delete this comment",
                data=None
            )

        # Store comment details for response before deletion
        comment_details = {
            "comment_id": comment.id,
            "comment_type": comment.comment_type.value if hasattr(comment, 'comment_type') else None,
            "parent_comment_id": comment.parent_comment_id,
            "root_comment_id": comment.root_comment_id,
            "depth_level": comment.depth_level,
            "thread_position": comment.thread_position,
            "commenter_id": comment.commenter_id,
            "comment_text": comment.comment_text,
            "reply_count": comment.reply_count,
            "is_resolved": comment.is_resolved,
            "resolution_note": comment.resolution_note,
            "anchor_data": {
                "content_version_id": anchor.content_version_id,
                "absolute_start": anchor.absolute_start,
                "absolute_end": anchor.absolute_end,
                "highlighted_text": anchor.highlighted_text,
                "status": anchor.status
            }
        }

        deleted_count = 0
        is_root_comment = comment.depth_level == 0
        
        # Automatically determine deletion strategy based on comment type
        if is_root_comment:
            # For root comments: Delete entire thread (comment and all replies)
            deleted_count = await soft_delete_comment_and_replies(db, comment, form.user_id)
            message = f"Root comment and thread deleted successfully. {deleted_count} comments deleted."
            
        else:
            # For reply comments: Delete single comment only
            # Check for replies to this comment
            replies_query = select(SectionContentComment).where(
                SectionContentComment.parent_comment_id == comment.id,
                SectionContentComment.is_deleted == False
            )
            replies_result = await db.execute(replies_query)
            has_replies = replies_result.first() is not None

            # Soft delete the comment
            comment.is_deleted = True
            comment.deleted_by = form.user_id
            comment.deleted_at = datetime.now(timezone.utc)
            comment.comment_text = "[Comment deleted]"
            deleted_count = 1
            
            # Mark anchor as deleted
            anchor.status = 'deleted'

            # Update parent's reply count
            if comment.parent_comment_id:
                parent_query = select(SectionContentComment).where(
                    SectionContentComment.id == comment.parent_comment_id
                )
                parent_result = await db.execute(parent_query)
                parent_comment = parent_result.scalar_one_or_none()
                
                if parent_comment:
                    parent_comment.reply_count = max(0, parent_comment.reply_count - 1)

            if has_replies:
                message = "Reply comment deleted successfully. Sub-replies are preserved in the thread."
            else:
                message = "Reply comment deleted successfully."

        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data={
                **comment_details,
                "deleted_count": deleted_count,
                "deletion_info": {
                    "deleted_by": form.user_id,
                    "deleted_at": datetime.now(timezone.utc).isoformat(),
                    "is_root_comment": is_root_comment,
                    "deletion_type": "thread_deletion" if is_root_comment else "single_comment",
                    "had_replies": comment_details["reply_count"] > 0,
                    "anchor_status_updated": True
                }
            }
        )
        
    except Exception as e:
        logger.error(f"Error deleting section comment: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting section comment: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test 1: Delete single reply comment
    # print("=== Test 1: Delete Reply Comment ===")
    # delete_reply_request = DeleteSectionCommentForm(
    #     org_id=1,
    #     protocol_id=4,
    #     section_id=1,
    #     content_version_id=1,
    #     user_id=10,  # Must be original commenter
    #     comment_id=4   # Reply comment (depth_level > 0)
    # )
    
    # result = test_handler(handler, delete_reply_request, stage='dev')
    # print("Delete reply comment result:", result)
    
    # Test 2: Delete root comment (will automatically delete entire thread)
    print("\n=== Test 2: Delete Root Comment (Auto Thread Deletion) ===")
    delete_root_request = DeleteSectionCommentForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        content_version_id=1,
        user_id=9,  # Must be original commenter of root comment
        comment_id=1   # Root comment (depth_level = 0)
    )
    
    result = test_handler(handler, delete_root_request, stage='dev')
    print("Delete root comment result:", result)