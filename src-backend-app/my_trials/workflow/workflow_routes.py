from fastapi import APIRouter, Query
from typing import Optional

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import CurrentUserContext

# Section workflow (unified: returns workflow_type + stages or blocks)
from my_trials.workflow.handler_section_workflow         import handler as section_workflow_handler, GetSectionWorkflowForm

# Stage handlers
from my_trials.workflow.stage.handler_stage_advance      import handler as stage_advance_handler, AdvanceStageForm
from my_trials.workflow.stage.handler_stage_edit_start   import handler as stage_edit_start_handler, EditStartForm
from my_trials.workflow.stage.handler_stage_edit_finish  import handler as stage_edit_finish_handler, EditFinishForm
from my_trials.workflow.activity.handler_activity_list   import handler as activity_list_handler, GetActivityListForm
from my_trials.workflow.activity.handler_activity_detail import handler as activity_detail_handler, GetActivityDetailForm

# Content handlers
from my_trials.workflow.content.handler_content_get      import handler as content_get_handler, GetContentForm
from my_trials.workflow.content.handler_content_save     import handler as content_save_handler, SaveContentForm

# Comment handlers
from my_trials.workflow.comments.handler_comment_add          import handler as add_comment_handler, AddSectionCommentForm
from my_trials.workflow.comments.handler_comment_reply_add    import handler as add_reply_comment_handler, AddReplyCommentForm
from my_trials.workflow.comments.handler_comment_delete       import handler as delete_comment_handler, DeleteCommentForm
from common.sqlalchemy_models.my_trials._main.enum            import CommentType
from my_trials.workflow.comments.handler_comment_details      import handler as get_comments_handler, GetCommentsForm
from my_trials.workflow.comments.handler_comment_edit         import handler as edit_comment_handler, EditCommentForm

# Direct content handlers
from my_trials.workflow.direct_content.handler_direct_content_add     import handler as direct_add_handler, AddDirectContentBlockForm
from my_trials.workflow.direct_content.handler_direct_content_save    import handler as direct_save_handler, SaveDirectContentBlockForm
from my_trials.workflow.direct_content.handler_direct_content_delete  import handler as direct_delete_handler, DeleteDirectContentBlockForm
from my_trials.workflow.direct_content.handler_direct_content_reorder import handler as direct_reorder_handler, ReorderDirectContentBlocksForm


workflow_router = APIRouter()


# ================================================
# UNIFIED SECTION WORKFLOW
# ================================================

@workflow_router.get("/section/workflow/{trial_id}/{module_id}/{deliverable_id}/{section_id}")
async def get_section_workflow(
    user_context: CurrentUserContext,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Get the workflow type and its data for a section.

    Returns workflow_type + workflow_stages (approval) or blocks (direct)
    so the frontend can render the correct UI.
    """
    request_data = GetSectionWorkflowForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
    )
    return await section_workflow_handler(request_data, db_t)


# ================================================
# APPROVAL — STAGE ROUTES
# ================================================

@workflow_router.post("/approval/stage/advance/{deliverable_id}/{section_id}")
async def advance_stage(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    request_data: AdvanceStageForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Advance (or retreat) the workflow to a target stage."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    return await stage_advance_handler(request_data, db_t)


@workflow_router.post("/approval/stage/lock/{deliverable_id}/{section_id}/{stage_id}")
async def lock_stage(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Lock the current stage for editing."""
    request_data = EditStartForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id
    )
    return await stage_edit_start_handler(request_data, db_t)


@workflow_router.delete("/approval/stage/lock/{deliverable_id}/{section_id}/{stage_id}")
async def unlock_stage(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Unlock the current stage after editing."""
    request_data = EditFinishForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id
    )
    return await stage_edit_finish_handler(request_data, db_t)


# ================================================
# APPROVAL — ACTIVITY ROUTES
# ================================================

@workflow_router.get("/approval/activity/list/{trial_id}/{module_id}/{deliverable_id}/{section_id}/{stage_id}")
async def get_activity_list(
    user_context: CurrentUserContext,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Get the activity log for a section (no content or comments)."""
    request_data = GetActivityListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id,
    )
    return await activity_list_handler(request_data, db_t)


@workflow_router.get("/approval/activity/detail/{association_id}/{trial_id}/{module_id}/{deliverable_id}/{section_id}/{stage_id}")
async def get_activity_detail(
    user_context: CurrentUserContext,
    association_id: int,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
    include_comments: bool = False,
):
    """Get a single activity entry with content snapshot and optional comment/feedback snapshot."""
    request_data = GetActivityDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        association_id=association_id,
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id,
        include_comments=include_comments,
    )
    return await activity_detail_handler(request_data, db_t)


# ================================================
# APPROVAL — CONTENT ROUTES
# ================================================

@workflow_router.get("/approval/content/detail/{trial_id}/{module_id}/{deliverable_id}/{section_id}/{stage_id}")
async def get_content_detail(
    user_context: CurrentUserContext,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
    content_id: Optional[int] = Query(default=None, description="Fetch a specific historical content version")
):
    """Get the current content for a stage, or a specific historical version by content_id."""
    request_data = GetContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id,
        content_id=content_id
    )
    return await content_get_handler(request_data, db_t)


@workflow_router.put("/approval/content/save/{deliverable_id}/{section_id}/{stage_id}")
async def save_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    request_data: SaveContentForm,
    db_m: WebsiteDB,
    db_t: PortalDB,
    content_id: Optional[int] = Query(default=None, description="ID of existing content to update; omit to create new content with a fresh association")
):
    """Save updated content text (stage must be locked by the requesting user).
    Omit content_id to create new content with a fresh association.
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.stage_id = stage_id
    request_data.content_id = content_id
    return await content_save_handler(request_data, db_t)


# ================================================
# APPROVAL — COMMENT ROUTES
# ================================================

@workflow_router.post("/approval/comments/add/{section_id}/{stage_id}/{trial_id}/{association_id}")
async def add_section_comment(
    user_context: CurrentUserContext,
    section_id: int,
    stage_id: int,
    trial_id: int,
    association_id: int,
    request_data: AddSectionCommentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Add a comment to a section's active association."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.section_id = section_id
    request_data.stage_id = stage_id
    request_data.trial_id = trial_id
    request_data.association_id = association_id
    return await add_comment_handler(request_data, db_t)


@workflow_router.post("/approval/comments/reply/{deliverable_id}/{section_id}/{stage_id}/{parent_comment_id}")
async def add_reply_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    parent_comment_id: int,
    request_data: AddReplyCommentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Add a reply to an existing comment."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.stage_id = stage_id
    request_data.parent_comment_id = parent_comment_id
    return await add_reply_comment_handler(request_data, db_t)


@workflow_router.get("/approval/comments/detail/{trial_id}/{module_id}/{deliverable_id}/{section_id}/{stage_id}")
async def get_section_comments(
    user_context: CurrentUserContext,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
    association_id: Optional[int] = None,
    include_deleted: bool = False,
):
    """Get all inline comments (with anchor data) for a section."""
    request_data = GetCommentsForm(
        comment_type=CommentType.COMMENT,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id,
        association_id=association_id,
        include_deleted=include_deleted,
    )
    return await get_comments_handler(request_data, db_t)


@workflow_router.put("/approval/comments/{section_id}/{stage_id}/{trial_id}/{comment_id}")
async def edit_section_comment(
    user_context: CurrentUserContext,
    section_id: int,
    stage_id: int,
    trial_id: int,
    comment_id: int,
    request_data: EditCommentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Edit a comment's text or resolve/unresolve it."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.section_id = section_id
    request_data.stage_id = stage_id
    request_data.trial_id = trial_id
    request_data.comment_type = CommentType.COMMENT
    request_data.comment_id = comment_id
    return await edit_comment_handler(request_data, db_t)


@workflow_router.delete("/approval/comments/{section_id}/{stage_id}/{trial_id}/{comment_id}")
async def delete_section_comment(
    user_context: CurrentUserContext,
    section_id: int,
    stage_id: int,
    trial_id: int,
    comment_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Soft-delete a comment (and its thread if it is a root comment)."""
    request_data = DeleteCommentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        section_id=section_id,
        stage_id=stage_id,
        comment_type=CommentType.COMMENT,
        comment_id=comment_id
    )
    return await delete_comment_handler(request_data, db_t)


# ================================================
# APPROVAL — FEEDBACK ROUTES
# ================================================

@workflow_router.get("/approval/feedback/detail/{trial_id}/{module_id}/{deliverable_id}/{section_id}/{stage_id}")
async def get_section_feedbacks(
    user_context: CurrentUserContext,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
    association_id: Optional[int] = None,
    include_deleted: bool = False,
):
    """Get all general feedbacks for a section."""
    request_data = GetCommentsForm(
        comment_type=CommentType.FEEDBACK,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id,
        association_id=association_id,
        include_deleted=include_deleted,
    )
    return await get_comments_handler(request_data, db_t)


@workflow_router.put("/approval/feedback/{section_id}/{stage_id}/{trial_id}/{feedback_id}")
async def update_section_feedback(
    user_context: CurrentUserContext,
    section_id: int,
    stage_id: int,
    trial_id: int,
    feedback_id: int,
    request_data: EditCommentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Update a feedback's text or resolution status."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.section_id = section_id
    request_data.stage_id = stage_id
    request_data.trial_id = trial_id
    request_data.comment_type = CommentType.FEEDBACK
    request_data.comment_id = feedback_id
    return await edit_comment_handler(request_data, db_t)


@workflow_router.delete("/approval/feedback/{section_id}/{stage_id}/{trial_id}/{feedback_id}")
async def delete_section_feedback(
    user_context: CurrentUserContext,
    section_id: int,
    stage_id: int,
    trial_id: int,
    feedback_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Soft-delete a feedback (and its replies if it is a root feedback)."""
    request_data = DeleteCommentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        section_id=section_id,
        stage_id=stage_id,
        comment_type=CommentType.FEEDBACK,
        comment_id=feedback_id
    )
    return await delete_comment_handler(request_data, db_t)


# ================================================
# DIRECT — CONTENT ROUTES
# ================================================

@workflow_router.post("/direct/add/{trial_id}/{module_id}/{deliverable_id}/{section_id}")
async def add_direct_content_block(
    user_context: CurrentUserContext,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    request_data: AddDirectContentBlockForm,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Add a new content block to a direct-workflow section."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.trial_id = trial_id
    request_data.module_id = module_id
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    return await direct_add_handler(request_data, db_t)


@workflow_router.put("/direct/save/{trial_id}/{module_id}/{deliverable_id}/{section_id}/{block_id}")
async def save_direct_content_block(
    user_context: CurrentUserContext,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    block_id: int,
    request_data: SaveDirectContentBlockForm,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Save updated content for a direct content block."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.trial_id = trial_id
    request_data.module_id = module_id
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.block_id = block_id
    return await direct_save_handler(request_data, db_t)


@workflow_router.delete("/direct/delete/{trial_id}/{module_id}/{deliverable_id}/{section_id}/{block_id}")
async def delete_direct_content_block(
    user_context: CurrentUserContext,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    block_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Soft-delete a direct content block (sets is_current=False)."""
    request_data = DeleteDirectContentBlockForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        block_id=block_id,
    )
    return await direct_delete_handler(request_data, db_t)


@workflow_router.put("/direct/reorder/{trial_id}/{module_id}/{deliverable_id}/{section_id}")
async def reorder_direct_content_blocks(
    user_context: CurrentUserContext,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    request_data: ReorderDirectContentBlocksForm,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Reorder direct content blocks by providing the desired block ID sequence."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.trial_id = trial_id
    request_data.module_id = module_id
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    return await direct_reorder_handler(request_data, db_t)


