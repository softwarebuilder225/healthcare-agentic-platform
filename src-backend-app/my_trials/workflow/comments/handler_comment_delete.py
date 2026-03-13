import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum     import CommentType, AccessLevel
from common.sqlalchemy_models.my_trials._main.workflow import StageContentComment, StageContentAssociation, StageContentCommentAnchor
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


async def soft_delete_comment_and_replies(db: DBSession, comment: StageContentComment, deleter_id: int) -> int:
    """
    Recursively soft delete a comment and all its replies.
    Also hard-deletes any anchor rows associated with each comment.
    Returns the number of comments deleted.
    """
    deleted_count = 0

    replies_result = await db.execute(
        select(StageContentComment).where(
            StageContentComment.parent_comment_id == comment.id,
            StageContentComment.is_deleted == False
        )
    )
    for reply in replies_result.scalars().all():
        deleted_count += await soft_delete_comment_and_replies(db, reply, deleter_id)

    if not comment.is_deleted:
        comment.is_deleted = True
        comment.deleted_by = deleter_id
        comment.deleted_at = datetime.now(timezone.utc)
        comment.comment_text = "[Comment deleted]"
        deleted_count += 1

        anchor_result = await db.execute(
            select(StageContentCommentAnchor).where(
                StageContentCommentAnchor.comment_id == comment.id
            )
        )
        for anchor in anchor_result.scalars().all():
            await db.delete(anchor)

    return deleted_count



class DeleteCommentForm(BaseModel):
    """
    Request model for deleting (soft delete) a comment or feedback.

    - COMMENT: anchored to specific content text; anchor status is updated on delete.
    - FEEDBACK: applies to the whole content (no anchor); only the original author can delete.
    """
    org_id          : int           = Field(..., description="Organization ID")
    trial_id        : int           = Field(..., description="Trial ID")
    section_id      : int           = Field(..., description="Section ID")
    stage_id        : int           = Field(..., description="Stage ID")
    comment_id      : int           = Field(..., description="Comment/Feedback ID to delete")
    comment_type    : CommentType   = Field(..., description="COMMENT (inline/anchored) or FEEDBACK (general)")
    user_id         : int           = Field(..., description="User ID")


async def handler(form: DeleteCommentForm, db: DBSession):
    try:
        # Check permission using trial_id passed from the route
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_stage_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=form.trial_id,
            section_id=form.section_id,
            stage_id=form.stage_id,
            required_level=AccessLevel.VIEW
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this stage", data=None)

        # Load the comment and verify it belongs to this stage
        comment_result = await db.execute(
            select(StageContentComment).where(
                StageContentComment.id == form.comment_id,
                StageContentComment.comment_type == form.comment_type
            )
        )
        comment = comment_result.scalar_one_or_none()
        if not comment:
            return StandardResponse(status=ResponseStatus.ERROR, message=f"{form.comment_type.value.title()} not found", data=None)

        assoc_result = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.id == comment.association_id,
                StageContentAssociation.section_id == form.section_id
            )
        )
        if not assoc_result.scalar_one_or_none():
            return StandardResponse(status=ResponseStatus.ERROR, message=f"{form.comment_type.value.title()} does not belong to this section", data=None)

        # FEEDBACK: only the original author can delete
        if form.comment_type == CommentType.FEEDBACK and comment.created_by != form.user_id:
            return StandardResponse(status=ResponseStatus.ERROR, message="Only the feedback author can delete this feedback", data=None)

        if comment.is_deleted:
            return StandardResponse(status=ResponseStatus.ERROR, message="Already deleted", data=None)

        deleted_count = 0
        is_root = comment.depth_level == 0
        anchor = None

        if is_root:
            deleted_count = await soft_delete_comment_and_replies(db, comment, form.user_id)
            message = f"Root {form.comment_type.value} and thread deleted. {deleted_count} records deleted."
        else:
            replies_result = await db.execute(
                select(StageContentComment).where(
                    StageContentComment.parent_comment_id == comment.id,
                    StageContentComment.is_deleted == False
                )
            )
            has_replies = replies_result.first() is not None

            comment.is_deleted = True
            comment.deleted_by = form.user_id
            comment.deleted_at = datetime.now(timezone.utc)
            comment.comment_text = "[Comment deleted]"
            deleted_count = 1

            # Hard-delete anchor row for inline comments
            if form.comment_type == CommentType.COMMENT:
                anchor_result = await db.execute(
                    select(StageContentCommentAnchor).where(
                        StageContentCommentAnchor.comment_id == comment.id
                    )
                )
                anchor = anchor_result.scalar_one_or_none()
                if anchor:
                    await db.delete(anchor)

            if comment.parent_comment_id:
                parent_result = await db.execute(
                    select(StageContentComment).where(StageContentComment.id == comment.parent_comment_id)
                )
                parent = parent_result.scalar_one_or_none()
                if parent:
                    parent.reply_count = max(0, parent.reply_count - 1)

            message = f"Reply {form.comment_type.value} deleted." + (" Sub-replies preserved." if has_replies else "")

        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data={
                "deleted_count": deleted_count,
                "deletion_info": {
                    "deleted_by": form.user_id,
                    "deleted_at": datetime.now(timezone.utc).isoformat(),
                    "is_root": is_root,
                    "deletion_type": "thread_deletion" if is_root else "single",
                    "anchor_status_updated": anchor is not None,
                }
            }
        )

    except Exception as e:
        logger.error(f"Error deleting {form.comment_type.value}: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting {form.comment_type.value}: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    from common.utils.utils_test import test_handler

    # Test 1: Delete single reply comment


    # Test 2: Delete root comment (will automatically delete entire thread)
    print("\n=== Test 2: Delete Root Comment (Auto Thread Deletion) ===")
    delete_root_request = DeleteCommentForm(
        org_id=159,
        trial_id=5,
        section_id=6,
        stage_id=14,
        user_id=73,
        comment_type=CommentType.FEEDBACK,
        comment_id=20   # Root comment (depth_level = 0)
    )

    result = test_handler(handler, delete_root_request, stage='dev', db='t')
    print("Delete root comment result:", result)