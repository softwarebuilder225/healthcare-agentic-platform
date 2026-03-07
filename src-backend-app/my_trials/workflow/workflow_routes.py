from fastapi import APIRouter, Query
from typing import Optional

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import CurrentUserContext

# Stage handlers
from my_trials.workflow.stage.handler_stage_list         import handler as stage_list_handler, GetStageListForm
from my_trials.workflow.stage.handler_stage_advance      import handler as stage_advance_handler, AdvanceStageForm
from my_trials.workflow.stage.handler_stage_edit_start   import handler as stage_edit_start_handler, EditStartForm
from my_trials.workflow.stage.handler_stage_edit_finish  import handler as stage_edit_finish_handler, EditFinishForm
from my_trials.workflow.stage.handler_stage_activity     import handler as stage_activity_handler, GetStageActivityForm

# Content handlers
from my_trials.workflow.content.handler_content_get      import handler as content_get_handler, GetContentForm
from my_trials.workflow.content.handler_content_save     import handler as content_save_handler, SaveContentForm

# Comment handlers
from my_trials.workflow.comments.handler_comment_add          import handler as add_comment_handler, AddSectionCommentForm
from my_trials.workflow.comments.handler_comment_reply_add    import handler as add_reply_comment_handler, AddReplyCommentForm
from my_trials.workflow.comments.handler_comment_delete       import handler as delete_comment_handler, DeleteSectionCommentForm
from my_trials.workflow.comments.handler_comment_details      import handler as get_comment_detail_handler, GetContentCommentsForm
from my_trials.workflow.comments.handler_comment_edit         import handler as edit_comment_handler, EditSectionCommentForm

from my_trials.workflow.comments.handler_feedback_details     import handler as get_feedback_detail_handler, GetSectionFeedbacksForm
from my_trials.workflow.comments.handler_feedback_update      import handler as update_feedback_handler, UpdateSectionFeedbackForm
from my_trials.workflow.comments.handler_feedback_delete      import handler as delete_feedback_handler, DeleteSectionFeedbackForm


workflow_router = APIRouter()


# ================================================
# STAGE ROUTES
# ================================================

@workflow_router.get("/stage/list/{deliverable_id}/{section_id}")
async def get_stage_list(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Get all workflow stages for a section."""
    request_data = GetStageListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )
    return await stage_list_handler(request_data, db_t)


@workflow_router.post("/stage/advance/{deliverable_id}/{section_id}")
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


@workflow_router.get("/stage/activity/{deliverable_id}/{section_id}")
async def get_stage_activity(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    module_id: int,
    trial_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Get workflow activity log for a section."""
    request_data = GetStageActivityForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        module_id=module_id,
        trial_id=trial_id
    )
    return await stage_activity_handler(request_data, db_t)


@workflow_router.post("/stage/lock/{deliverable_id}/{section_id}/{stage_id}")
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


@workflow_router.delete("/stage/lock/{deliverable_id}/{section_id}/{stage_id}")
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
# CONTENT ROUTES
# ================================================

@workflow_router.get("/content/detail/{deliverable_id}/{section_id}/{stage_id}")
async def get_content_detail(
    user_context: CurrentUserContext,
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
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id,
        content_id=content_id
    )
    return await content_get_handler(request_data, db_t)


@workflow_router.put("/content/save/{deliverable_id}/{section_id}/{stage_id}/{content_id}")
async def save_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    content_id: int,
    request_data: SaveContentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Save updated content text (stage must be locked by the requesting user)."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.stage_id = stage_id
    request_data.content_id = content_id
    return await content_save_handler(request_data, db_t)


# ================================================
# COMMENT ROUTES
# ================================================

@workflow_router.post("/comments/add/{deliverable_id}/{section_id}/{stage_id}/{association_id}")
async def add_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    association_id: int,
    request_data: AddSectionCommentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Add a comment to a section's active association."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.stage_id = stage_id
    request_data.association_id = association_id
    return await add_comment_handler(request_data, db_t)


@workflow_router.post("/comments/reply/{deliverable_id}/{section_id}/{stage_id}/{parent_comment_id}")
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


@workflow_router.delete("/comments/{deliverable_id}/{section_id}/{stage_id}/{association_id}/{comment_id}")
async def delete_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    association_id: int,
    comment_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Soft-delete a comment (and its thread if it is a root comment)."""
    request_data = DeleteSectionCommentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id,
        association_id=association_id,
        comment_id=comment_id
    )
    return await delete_comment_handler(request_data, db_t)


@workflow_router.get("/comments/detail/{deliverable_id}/{section_id}/{stage_id}/{association_id}")
async def get_content_comments(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    association_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Get all comments for a specific association."""
    request_data = GetContentCommentsForm(
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id,
        association_id=association_id
    )
    return await get_comment_detail_handler(request_data, db_t)


@workflow_router.put("/comments/{deliverable_id}/{section_id}/{stage_id}/{association_id}/{comment_id}")
async def edit_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    association_id: int,
    comment_id: int,
    request_data: EditSectionCommentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Edit a comment's text or resolve/unresolve it."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.stage_id = stage_id
    request_data.association_id = association_id
    request_data.comment_id = comment_id
    return await edit_comment_handler(request_data, db_t)


# ================================================
# FEEDBACK ROUTES
# ================================================

@workflow_router.get("/feedback/detail/{deliverable_id}/{section_id}/{stage_id}")
async def get_section_feedbacks(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Get all feedbacks across all associations for a section."""
    request_data = GetSectionFeedbacksForm(
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id
    )
    return await get_feedback_detail_handler(request_data, db_t)


@workflow_router.patch("/feedback/{deliverable_id}/{section_id}/{stage_id}/{feedback_id}")
async def update_section_feedback(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    feedback_id: int,
    request_data: UpdateSectionFeedbackForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Update a feedback's text or resolution status."""
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.stage_id = stage_id
    request_data.feedback_id = feedback_id
    return await update_feedback_handler(request_data, db_t)


@workflow_router.delete("/feedback/{deliverable_id}/{section_id}/{stage_id}/{feedback_id}")
async def delete_section_feedback(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    stage_id: int,
    feedback_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Soft-delete a feedback (and its replies if it is a root feedback)."""
    request_data = DeleteSectionFeedbackForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        stage_id=stage_id,
        feedback_id=feedback_id
    )
    return await delete_feedback_handler(request_data, db_t)


