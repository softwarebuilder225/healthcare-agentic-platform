import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.approval import StageContentComment, StageContentAssociation, StageContentCommentAnchor
from common.sqlalchemy_models.my_trials._main.enum import CommentType, AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditCommentForm(BaseModel):
    """
    Request model for editing a comment or feedback.

    - COMMENT: anchored to specific content text.
      Only the original author can edit text/content_reference; anyone can resolve.
    - FEEDBACK: applies to the whole content (no anchor).
      Only the original author can edit text; anyone can resolve.
    """
    section_id        : int                      = Field(..., description="Section ID")
    stage_id          : int                      = Field(..., description="Stage ID")
    trial_id          : int                      = Field(..., description="Trial ID")
    comment_type      : Optional[CommentType]    = Field(None, description="COMMENT (inline/anchored) or FEEDBACK (general)")
    comment_id        : int                      = Field(..., description="Comment/Feedback ID to edit")
    comment_text      : Optional[str]            = Field(None, description="Updated text")
    is_resolved       : Optional[bool]           = Field(None, description="Whether resolved")
    resolution_note   : Optional[str]            = Field(None, description="Resolution note")

    org_id            : Optional[int]            = Field(None, description="Organization ID")
    user_id           : Optional[int]            = Field(None, description="User ID")


async def handler(form: EditCommentForm, db: DBSession):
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
        comment_filter = [StageContentComment.id == form.comment_id]
        if form.comment_type is not None:
            comment_filter.append(StageContentComment.comment_type == form.comment_type)
        comment_result = await db.execute(
            select(StageContentComment).where(*comment_filter)
        )
        comment = comment_result.scalar_one_or_none()
        comment_label = form.comment_type.value.title() if form.comment_type else "Comment"
        if not comment:
            return StandardResponse(status=ResponseStatus.ERROR, message=f"{comment_label} not found", data=None)

        assoc_result = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.id == comment.association_id,
                StageContentAssociation.stage_id == form.stage_id
            )
        )
        if not assoc_result.scalar_one_or_none():
            return StandardResponse(status=ResponseStatus.ERROR, message=f"{comment_label} does not belong to this stage", data=None)

        # Fetch anchor for COMMENT type only
        anchor = None
        if (form.comment_type is None and comment.comment_type == CommentType.COMMENT) or form.comment_type == CommentType.COMMENT:
            anchor_result = await db.execute(
                select(StageContentCommentAnchor).where(
                    StageContentCommentAnchor.comment_id == comment.id
                )
            )
            anchor = anchor_result.scalar_one_or_none()

        if comment.is_deleted:
            return StandardResponse(status=ResponseStatus.ERROR, message="Cannot edit a deleted record", data=None)

        # Only the original author can edit text
        editing_content = form.comment_text is not None
        if editing_content and comment.created_by != form.user_id:
            return StandardResponse(status=ResponseStatus.ERROR, message="Only the original author can edit the text", data=None)

        changes_made = []

        if form.comment_text is not None:
            comment.comment_text = form.comment_text
            comment.updated_by = form.user_id
            changes_made.append("text")

        if form.is_resolved is not None:
            comment.is_resolved = form.is_resolved
            changes_made.append("resolution status")
            if form.is_resolved:
                comment.resolved_at = datetime.now(timezone.utc)
                comment.resolved_by = form.user_id
            else:
                comment.resolved_at = None
                comment.resolved_by = None
                if form.resolution_note is None:
                    comment.resolution_note = None

        if form.resolution_note is not None:
            comment.resolution_note = form.resolution_note
            changes_made.append("resolution note")

        if not changes_made:
            return StandardResponse(status=ResponseStatus.ERROR, message="No changes provided to update", data=None)

        await db.commit()
        await db.refresh(comment)

        response_data = {
            "comment_id": comment.id,
            "comment_type": comment.comment_type.value,
            "commenter_id": comment.created_by,
            "comment_text": comment.comment_text,
            "parent_comment_id": comment.parent_comment_id,
            "root_comment_id": comment.root_comment_id,
            "depth_level": comment.depth_level,
            "reply_count": comment.reply_count,
            "is_resolved": comment.is_resolved,
            "resolution_note": comment.resolution_note,
            "resolved_by": comment.resolved_by,
            "resolved_at": comment.resolved_at.isoformat() if comment.resolved_at else None,
            "is_edited": comment.updated_at is not None and comment.updated_at > comment.created_at,
            "edited_by": comment.updated_by,
            "edited_at": comment.updated_at.isoformat() if comment.updated_at else None,
            "is_deleted": comment.is_deleted,
            "changes_made": changes_made,
        }

        if anchor:
            response_data["anchor_data"] = {
                "content_id": anchor.content_id,
                "absolute_start": anchor.absolute_start,
                "absolute_end": anchor.absolute_end,
                "highlighted_text": anchor.highlighted_text,
                "status": anchor.status,
            }

        comment_label = form.comment_type.value.title() if form.comment_type else "Comment"
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"{comment_label} updated. Changes: {', '.join(changes_made)}",
            data=response_data
        )

    except Exception as e:
        comment_label = form.comment_type.value if form.comment_type else "comment"
        logger.error(f"Error editing {comment_label}: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error editing {comment_label}: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    # Test 1: Edit comment text
    print("=== Test 1: Edit Comment Text ===")
    edit_request = EditCommentForm(
        org_id=1,
        user_id=1,
        section_id=22,
        stage_id=2,
        trial_id=1,
        comment_type="feedback",
        comment_id=1,
        comment_text="Updated: This section needs more detail on the primary endpoint measurement methodology.",
    )
    result = test_handler(handler, edit_request, stage='dev', db='t')
    print("Edit comment result:", result)

    # # Test 2: Resolve comment (can be done by any user)
    # print("\n=== Test 2: Resolve Comment ===")
    # resolve_request = EditCommentForm(
    #     org_id=1,
    #     user_id=1,
    #     section_id=22,
    #     stage_id=2,
    #     trial_id=1,
    #     comment_type="comment",
    #     comment_id=3,
    #     is_resolved=True,
    #     resolution_note="Addressed in revision.",
    #     resolved_by=1
    # )
    # result = test_handler(handler, resolve_request, stage='dev', db='t')
    # print("Resolve comment result:", result)

    # # Test 3: Unresolve comment
    # print("\n=== Test 3: Unresolve Comment ===")
    # unresolve_request = EditCommentForm(
    #     org_id=1,
    #     user_id=1,
    #     section_id=22,
    #     stage_id=2,
    #     trial_id=1,
    #     comment_type="comment",
    #     comment_id=3,
    #     is_resolved=False,
    # )
    # result = test_handler(handler, unresolve_request, stage='dev', db='t')
    # print("Unresolve comment result:", result)