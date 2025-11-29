import logging

from datetime import datetime, timezone
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.sqlalchemy_models.my_trials.protocol.approval import SectionContentComment, SectionCommentAnchor


logger = logging.getLogger(__name__)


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
