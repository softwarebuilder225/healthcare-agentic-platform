import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.approval import (
    StageContentAssociation,
    StageContentComment,
    StageContentCommentAnchor,
)
from common.sqlalchemy_models.my_trials._main.enum import CommentType
from common.utils.utils_user_details import _get_user_details
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)

class GetCommentsForm(BaseModel):
    comment_type    : CommentType            = Field(...)
    trial_id        : int                    = Field(...)
    module_id       : int                    = Field(...)
    deliverable_id  : int                    = Field(...)
    section_id      : int                    = Field(...)
    stage_id        : int                    = Field(...)
    association_id  : Optional[int]          = Field(None, description="Optionally filter to a single association")
    include_deleted : bool                   = Field(default=False)
    org_id          : Optional[int]          = Field(None)
    user_id         : Optional[int]          = Field(None)


# Response Models
class CommentEntry(BaseModel):
    """Single comment or feedback entry"""
    id: int
    comment_type: str
    parent_comment_id: Optional[int] = None
    root_comment_id: Optional[int] = None
    depth_level: int
    thread_position: int

    association_id: int

    commenter_id: int
    commenter_details: Optional[Dict[str, Any]] = None

    comment_text: str

    reply_count: int
    is_resolved: bool
    resolution_note: Optional[str] = None
    resolved_by_details: Optional[Dict[str, Any]] = None

    is_edited: bool
    edited_by_details: Optional[Dict[str, Any]] = None

    is_deleted: bool
    deleted_by_details: Optional[Dict[str, Any]] = None

    created_at: str
    updated_at: Optional[str] = None

    anchor_data: Optional[Dict[str, Any]] = None
    replies: Optional[List["CommentEntry"]] = None


class SectionCommentsResponse(BaseModel):
    section_id: int
    org_id: int
    comment_type: str
    total: int
    active: int
    deleted: int
    resolved: int
    pending: int
    max_depth: int
    entries: List[CommentEntry]


CommentEntry.model_rebuild()


def _u(user_details: dict, uid: Optional[int], at=None) -> Optional[dict]:
    if not uid:
        return None
    user = user_details.get(uid, {"name": f"Unknown User ({uid})", "email": None, "profile_photo_thumbnail_url": None})
    return {**user, "at": at.isoformat() if at else None}


def _build_entry(comment: StageContentComment, row, user_details: dict) -> CommentEntry:
    is_edited = bool(comment.updated_at and comment.updated_at > comment.created_at)
    anchor_data = None
    if comment.comment_type == CommentType.COMMENT and row.anchor_id:
        anchor_data = {
            "anchor_id": row.anchor_id,
            "absolute_start": row.absolute_start,
            "absolute_end": row.absolute_end,
            "highlighted_text": row.highlighted_text,
            "content_reference": row.content_reference,
            "status": row.anchor_status,
            "confidence_score": row.confidence_score,
        }
    return CommentEntry(
        id=comment.id,
        comment_type=comment.comment_type.value if hasattr(comment.comment_type, 'value') else str(comment.comment_type),
        parent_comment_id=comment.parent_comment_id,
        root_comment_id=comment.root_comment_id,
        depth_level=comment.depth_level,
        thread_position=comment.thread_position,
        association_id=comment.association_id,
        commenter_id=comment.created_by,
        commenter_details=_u(user_details, comment.created_by),
        comment_text=comment.comment_text,
        reply_count=comment.reply_count,
        is_resolved=comment.is_resolved,
        resolution_note=comment.resolution_note,
        resolved_by_details=_u(user_details, comment.resolved_by, comment.resolved_at),
        is_edited=is_edited,
        edited_by_details=_u(user_details, comment.updated_by if is_edited else None, comment.updated_at if is_edited else None),
        is_deleted=comment.is_deleted,
        deleted_by_details=_u(user_details, comment.deleted_by, comment.deleted_at),
        anchor_data=anchor_data,
        created_at=comment.created_at.isoformat() if comment.created_at else None,
        updated_at=comment.updated_at.isoformat() if comment.updated_at else None,
        replies=[],
    )


def _build_tree(rows, user_details: dict) -> List[CommentEntry]:
    entries = {row.StageContentComment.id: _build_entry(row.StageContentComment, row, user_details) for row in rows}
    roots = []
    for row in rows:
        c = row.StageContentComment
        entry = entries[c.id]
        if c.depth_level == 0:
            roots.append(entry)
        elif c.parent_comment_id and c.parent_comment_id in entries:
            entries[c.parent_comment_id].replies.append(entry)

    def sort_tree(e: CommentEntry):
        if e.replies:
            e.replies.sort(key=lambda x: x.thread_position)
            for child in e.replies:
                sort_tree(child)

    roots.sort(key=lambda x: x.thread_position)
    for root in roots:
        sort_tree(root)
    return roots


async def handler(form: GetCommentsForm, db: DBSession):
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
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this section", data=None)

        # Scope to section via join; outerjoin anchor so COMMENT rows get anchor_data, FEEDBACK rows get nulls
        query = (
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
                StageContentAssociation.section_id == form.section_id,
                StageContentComment.comment_type == form.comment_type,
            )
        )
        if form.association_id:
            query = query.where(StageContentComment.association_id == form.association_id)
        if not form.include_deleted:
            query = query.where(StageContentComment.is_deleted == False)
        query = query.order_by(
            StageContentComment.root_comment_id.nulls_first(),
            StageContentComment.thread_position,
            StageContentComment.created_at,
        )

        rows = (await db.execute(query)).all()
        all_cs = [row.StageContentComment for row in rows]

        empty = SectionCommentsResponse(
            section_id=form.section_id, org_id=form.org_id,
            comment_type=form.comment_type.value,
            total=0, active=0, deleted=0, resolved=0, pending=0, max_depth=0, entries=[]
        )
        if not rows:
            return StandardResponse(status=ResponseStatus.SUCCESS, message="No comments found", data=empty.model_dump())

        user_ids = {uid for row in rows for uid in (row.StageContentComment.created_by, row.StageContentComment.resolved_by, row.StageContentComment.updated_by, row.StageContentComment.deleted_by) if uid}
        user_details = await _get_user_details(db, list(user_ids))

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(all_cs)} {form.comment_type.value.lower()}s",
            data=SectionCommentsResponse(
                section_id=form.section_id,
                org_id=form.org_id,
                comment_type=form.comment_type.value,
                total=len(all_cs),
                active=sum(1 for c in all_cs if not c.is_deleted),
                deleted=sum(1 for c in all_cs if c.is_deleted),
                resolved=sum(1 for c in all_cs if c.is_resolved and not c.is_deleted),
                pending=sum(1 for c in all_cs if not c.is_resolved and not c.is_deleted),
                max_depth=max((c.depth_level for c in all_cs), default=0),
                entries=_build_tree(rows, user_details),
            ).model_dump()
        )

    except Exception as e:
        logger.error(f"Error retrieving comments: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error retrieving comments: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    print("\n=== Test: Get all comments for section ===")
    result = test_handler(handler, GetCommentsForm(
        org_id=1,
        trial_id=1,
        section_id=22,
        stage_id=2,
        include_deleted=False,
        user_id=1,
        comment_type= "feedback"
    ), stage='dev', db='t')
    print("Result:", result)