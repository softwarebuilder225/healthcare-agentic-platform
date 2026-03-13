import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import aliased

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.workflow import (
    StageContentAssociation,
    StageContent,
    StageContentComment,
    StageContentCommentAnchor,
)
from common.sqlalchemy_models.my_trials._main.enum import CommentType
from common.utils.utils_user_details import _get_user_details
from common.permissions.permission_checker import PermissionChecker

# Re-use comment entry model and tree builder from the comment details handler
from my_trials.workflow.comments.handler_comment_details import CommentEntry, _build_entry, _build_tree, _u
from my_trials.workflow.activity.handler_activity_list import _make_label

logger = logging.getLogger(__name__)


class GetActivityDetailForm(BaseModel):
    association_id   : int  = Field(...)
    trial_id         : int  = Field(...)
    module_id        : int  = Field(...)
    deliverable_id   : int  = Field(...)
    section_id       : int  = Field(...)
    stage_id         : int  = Field(...)
    include_comments : bool = Field(default=False, description="Include inline comment and feedback snapshot up to this activity")
    org_id           : int  = Field(...)
    user_id          : int  = Field(...)


class ActivityDetailResponse(BaseModel):
    association_id  : int
    action          : str
    activity_label  : str
    stage_id        : int
    stage_name      : Optional[str] = None
    from_stage_id   : Optional[int] = None
    from_stage_name : Optional[str] = None
    is_current      : bool
    action_note     : Optional[str] = None
    action_metadata : Optional[Dict[str, Any]] = None
    user_details    : Optional[Dict[str, Any]] = None
    created_at      : Optional[str] = None
    content         : Optional[str] = None
    comments        : Optional[List[CommentEntry]] = None
    feedback        : Optional[List[CommentEntry]] = None


async def _fetch_snapshot(db, section_id: int, comment_type: CommentType, snapshot_time):
    """Return threaded comment/feedback entries that existed up to snapshot_time."""
    rows = (await db.execute(
        select(
            StageContentComment,
            StageContentCommentAnchor.id.label('anchor_id'),
            StageContentCommentAnchor.absolute_start,
            StageContentCommentAnchor.absolute_end,
            StageContentCommentAnchor.highlighted_text,
            StageContentCommentAnchor.content_reference,
            StageContentCommentAnchor.status.label('anchor_status'),
            StageContentCommentAnchor.confidence_score,
        )
        .join(StageContentAssociation, StageContentComment.association_id == StageContentAssociation.id)
        .outerjoin(StageContentCommentAnchor, StageContentComment.id == StageContentCommentAnchor.comment_id)
        .where(
            StageContentAssociation.section_id == section_id,
            StageContentComment.comment_type == comment_type,
            StageContentComment.is_deleted == False,
            StageContentComment.created_at <= snapshot_time,
        )
        .order_by(
            StageContentComment.root_comment_id.nulls_first(),
            StageContentComment.thread_position,
            StageContentComment.created_at,
        )
    )).all()
    return rows


async def handler(form: GetActivityDetailForm, db: DBSession):
    try:
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=form.trial_id,
            module_id=form.module_id,
            deliverable_id=form.deliverable_id,
            section_id=form.section_id
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied", data=None)

        StageAlias = aliased(MyTrialStage)
        FromStageAlias = aliased(MyTrialStage)

        row = (await db.execute(
            select(
                StageContentAssociation,
                StageAlias.stage_name.label('stage_name'),
                FromStageAlias.stage_name.label('from_stage_name'),
            )
            .outerjoin(StageAlias, StageAlias.id == StageContentAssociation.stage_id)
            .outerjoin(FromStageAlias, FromStageAlias.id == StageContentAssociation.from_stage_id)
            .where(
                StageContentAssociation.id == form.association_id,
                StageContentAssociation.section_id == form.section_id,
            )
        )).first()

        if not row:
            return StandardResponse(status=ResponseStatus.ERROR, message="Activity not found", data=None)

        assoc, stage_name, from_stage_name = row

        # Load content text
        content_text = None
        if assoc.content_id:
            content_row = await db.execute(
                select(StageContent.content).where(StageContent.id == assoc.content_id)
            )
            content_text = content_row.scalar_one_or_none()

        # Collect user IDs from the association itself
        user_ids = {assoc.user_id} if assoc.user_id else set()

        inline_comments = None
        feedback = None

        if form.include_comments and assoc.created_at:
            comment_rows = await _fetch_snapshot(db, form.section_id, CommentType.COMMENT, assoc.created_at)
            feedback_rows = await _fetch_snapshot(db, form.section_id, CommentType.FEEDBACK, assoc.created_at)

            for r in comment_rows + feedback_rows:
                c = r.StageContentComment
                for uid in (c.created_by, c.resolved_by, c.updated_by, c.deleted_by):
                    if uid:
                        user_ids.add(uid)

            user_details_map = await _get_user_details(db, list(user_ids))
            inline_comments = _build_tree(comment_rows, user_details_map)
            feedback = _build_tree(feedback_rows, user_details_map)
        else:
            user_details_map = await _get_user_details(db, list(user_ids))

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Activity detail retrieved",
            data=ActivityDetailResponse(
                association_id=assoc.id,
                action=assoc.action,
                activity_label=_make_label(assoc.action, stage_name, from_stage_name),
                stage_id=assoc.stage_id,
                stage_name=stage_name,
                from_stage_id=assoc.from_stage_id,
                from_stage_name=from_stage_name,
                is_current=assoc.is_current,
                action_note=assoc.comments,
                action_metadata=assoc.action_metadata,
                user_details=user_details_map.get(assoc.user_id) if assoc.user_id else None,
                created_at=assoc.created_at.isoformat() if assoc.created_at else None,
                content=content_text,
                comments=inline_comments,
                feedback=feedback,
            ).model_dump()
        )

    except Exception as e:
        logger.error(f"Error retrieving activity detail: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error retrieving activity detail: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    result = test_handler(handler, GetActivityDetailForm(
        association_id=1,
        section_id=22,
        stage_id=2,
        trial_id=1,
        include_comments=True,
        org_id=1,
        user_id=1,
    ), stage='dev', db='t')
    print(result)
