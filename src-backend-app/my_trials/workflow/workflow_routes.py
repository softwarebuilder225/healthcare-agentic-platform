from typing import Optional

from fastapi import APIRouter, Query

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import CurrentUserContext

# Import comment handlers
from my_trials.workflow.comments.handler_comment_add          import handler as add_comment_handler, AddSectionCommentForm
from my_trials.workflow.comments.handler_comment_reply_add    import handler as add_reply_comment_handler, AddReplyCommentForm
from my_trials.workflow.comments.handler_comment_delete       import handler as delete_comment_handler, DeleteSectionCommentForm
from my_trials.workflow.comments.handler_comment_details      import handler as get_comment_detail_handler, GetContentCommentsForm
from my_trials.workflow.comments.handler_comment_edit         import handler as edit_comment_handler, EditSectionCommentForm

from my_trials.workflow.comments.handler_feedback_details     import handler as get_feedback_detail_handler, GetSectionFeedbacksForm
from my_trials.workflow.comments.handler_feedback_update      import handler as update_feedback_handler, UpdateSectionFeedbackForm
from my_trials.workflow.comments.handler_feedback_delete      import handler as delete_feedback_handler, DeleteSectionFeedbackForm

# Import content handlers
from my_trials.workflow.contents.handler_content_details      import handler as get_content_detail_handler, GetContentForm
from my_trials.workflow.contents.handler_content_update       import handler as update_content_handler, UpdateSectionContentForm
from my_trials.workflow.contents.handler_lock_status_update   import handler as update_content_lock_status_handler, LockUnlockContentForm
from my_trials.workflow.contents.handler_content_edit         import handler as content_edit_handler, StartEditContentForm
from my_trials.workflow.contents.handler_content_edit_finish  import handler as content_finish_edit_handler, FinishEditContentForm

# Import stage handlers
from my_trials.workflow.stage.handler_workflow_stage_details        import handler as get_workflow_detail_handler, GetWorkflowDetailsForm
from my_trials.workflow.stage.handler_workflow_stage_event_logs     import handler as get_section_event_logs_handler, GetSectionEventLogs
from my_trials.workflow.stage.handler_workflow_stage_start          import handler as start_workflow_handler, StartApprovalWorkflowForm
from my_trials.workflow.stage.handler_workflow_stage_status_updates import handler as update_workflow_status_handler, WorkflowStatusUpdateForm


workflow_router = APIRouter()



# ================================================
# STAGE ROUTES
# ================================================

@workflow_router.get("/stage/detail/{deliverable_id}/{section_id}")
async def get_workflow_stage_details(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Get workflow stage details for a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    """
    request_data = GetWorkflowDetailsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )

    return await get_workflow_detail_handler(request_data, db_t)


@workflow_router.get("/stage/event-logs/{deliverable_id}/{section_id}")
async def get_section_event_logs(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
    content_version_id: Optional[int] = Query(None, description="Optional content version ID to filter by")
):
    """
    Get workflow event logs for a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID within the section (optional)
    """
    
    request_data = GetSectionEventLogs(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await get_section_event_logs_handler(request_data, db_t)


@workflow_router.post("/stage/start/{deliverable_id}/{section_id}")
async def start_approval_workflow(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    request_data: StartApprovalWorkflowForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Start approval workflow for a section by creating initial content version

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    """
    
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id

    return await start_workflow_handler(request_data, db_t)


@workflow_router.put("/stage/status-update/{deliverable_id}/{section_id}/{content_version_id}")
async def update_workflow_status(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    request_data: WorkflowStatusUpdateForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update workflow status for a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to update status for
    """
    
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_workflow_status_handler(request_data, db_t)


# ================================================
# CONTENT ROUTES
# ================================================

@workflow_router.get("/content/detail/{deliverable_id}/{section_id}")
async def get_content_details(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
    content_version_id: Optional[int] = Query(None, description="Optional content version ID to filter by")
):
    """
    Get content details for a section
    
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID within the section (optional)
    """
    request_data = GetContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await get_content_detail_handler(request_data, db_t)


@workflow_router.post("/content/edit/{deliverable_id}/{section_id}/{content_version_id}")
async def start_edit_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Start editing content for a specific section (locks content for the user)

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID within the section
    """
    request_data = StartEditContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await content_edit_handler(request_data, db_t)


@workflow_router.put("/content/update/{deliverable_id}/{section_id}/{content_version_id}")
async def update_section_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    request_data: UpdateSectionContentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update content for a section
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to update
    """

    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_content_handler(request_data, db_t)


@workflow_router.put("/content/finish-edit/{deliverable_id}/{section_id}/{content_version_id}")
async def finish_edit_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Finish editing content for a specific section (unlock content)

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID within the section
    """
    request_data = FinishEditContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await content_finish_edit_handler(request_data, db_t)


@workflow_router.put("/content/lock-status/{deliverable_id}/{section_id}/{content_version_id}")
async def update_content_lock_status(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    request_data: LockUnlockContentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update lock status for a section content
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to update lock status for
    """

    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_content_lock_status_handler(request_data, db_t)


# ================================================
# COMMENT ROUTES
# ================================================

@workflow_router.post("/comments/add/{deliverable_id}/{section_id}/{content_version_id}")
async def add_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    request_data: AddSectionCommentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Add a comment to a section
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to add the comment to
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await add_comment_handler(request_data, db_t)


@workflow_router.post("/comments/reply/{deliverable_id}/{section_id}/{parent_comment_id}")
async def add_reply_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    parent_comment_id: int,
    request_data: AddReplyCommentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Add a reply to an existing comment in a section

    - **parent_comment_id**: Parent comment ID to reply to
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.parent_comment_id = parent_comment_id

    return await add_reply_comment_handler(request_data, db_t)


@workflow_router.delete("/comments/delete/{deliverable_id}/{section_id}/{content_version_id}/{comment_id}")
async def delete_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    comment_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Delete a comment from a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to delete the comment from
    - **comment_id**: Comment ID to delete
    """
    request_data = DeleteSectionCommentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id,
        comment_id=comment_id
    )

    return await delete_comment_handler(request_data, db_t)


@workflow_router.get("/comments/detail/{deliverable_id}/{section_id}/{content_version_id}")
async def get_content_comments(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Get comments for a specific content version

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to retrieve comments for
    """
    request_data = GetContentCommentsForm(
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await get_comment_detail_handler(request_data, db_t)


@workflow_router.put("/comments/edit/{deliverable_id}/{section_id}/{content_version_id}/{comment_id}")
async def edit_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    comment_id: int,
    request_data: EditSectionCommentForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Edit a comment in a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to edit the comment in
    - **comment_id**: Comment ID to edit
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id
    request_data.comment_id = comment_id

    return await edit_comment_handler(request_data, db_t)


# ================================================
# FEEDBACK ROUTES
# ================================================

@workflow_router.get("/feedback/detail/{deliverable_id}/{section_id}")
async def get_section_feedbacks(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Get feedbacks for a specific section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    """
    request_data = GetSectionFeedbacksForm(
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )

    return await get_feedback_detail_handler(request_data, db_t)


@workflow_router.patch("/feedback/update/{deliverable_id}/{section_id}/{feedback_id}")
async def updated_section_feedback(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    feedback_id: int,
    request_data: UpdateSectionFeedbackForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Edit a feedback in a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **feedback_id**: Feedback ID to edit
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.feedback_id = feedback_id

    return await update_feedback_handler(request_data, db_t)


@workflow_router.delete("/feedback/delete/{deliverable_id}/{section_id}/{feedback_id}")
async def delete_section_feedback(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    feedback_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Delete a feedback from a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **feedback_id**: Feedback ID to delete
    """
    request_data = DeleteSectionFeedbackForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        feedback_id=feedback_id
    )

    return await delete_feedback_handler(request_data, db_t)
