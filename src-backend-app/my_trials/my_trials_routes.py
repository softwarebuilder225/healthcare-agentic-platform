import os
from typing import Annotated, Optional, List

from fastapi import APIRouter, Depends, Query
from common.models.api_models import StandardResponse, ResponseStatus

# Set default TYPE for my_trials routes
# os.environ.setdefault("TYPE", "portal")

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import CurrentUserContext, decode_token

# Import handlers
from my_trials._admin.trial.handler_my_trials_list import handler as list_trials_handler, TrialListForm
from my_trials._admin.trial.handler_my_trials_detail import handler as get_trial_detail_handler, MyTrialsDetailForm
from my_trials._admin.trial.handler_my_trials_edit import handler as edit_trial_handler, EditMyTrialsForm
from my_trials._admin.trial.handler_my_trials_update import handler as update_trial_handler, UpdateMyTrialsForm


# Import chat handlers
from my_trials.chat.handler_chat import (
    handler_enter_chat, handler_get_conversations, handler_get_conversation_history,
    handler_send_message, handler_load_more_messages, 
    handler_delete_conversation
)

# Import approval handlers
from my_trials.approval.comments.handler_comment_add                             import handler as add_comment_handler, AddSectionCommentForm
from my_trials.approval.comments.handler_comment_reply_add                       import handler as add_reply_comment_handler, AddReplyCommentForm
from my_trials.approval.comments.handler_comment_delete                          import handler as delete_comment_handler, DeleteSectionCommentForm
from my_trials.approval.comments.handler_comment_details                         import handler as get_comment_detail_handler, GetContentCommentsForm
from my_trials.approval.comments.handler_comment_edit                            import handler as edit_comment_handler, EditSectionCommentForm

from my_trials.approval.comments.handler_feedback_details                        import handler as get_feedback_detail_handler, GetSectionFeedbacksForm
from my_trials.approval.comments.handler_feedback_update                         import handler as update_feedback_handler, UpdateSectionFeedbackForm
from my_trials.approval.comments.handler_feedback_delete                         import handler as delete_feedback_handler, DeleteSectionFeedbackForm


from my_trials.approval.contents.handler_content_update                          import handler as update_content_handler, UpdateSectionContentForm
from my_trials.approval.contents.handler_lock_status_update                      import handler as update_content_lock_status_handler, LockUnlockContentForm
from my_trials.approval.contents.handler_content_edit                            import handler as content_edit_handler, StartEditContentForm
from my_trials.approval.contents.handler_content_edit_finish                     import handler as content_finish_edit_handler, FinishEditContentForm

# Import models
from common.models.my_trials.chat_models import (
    EnterChatForm, GetConversationsForm, GetConversationHistoryForm,
    SendMessageForm, LoadMoreMessagesForm, DeleteConversationForm
)

# Import the components router
from my_trials.components.component_routes import component_router

# Import the data hub router
from my_trials.data_hub.data_hub_routes import data_hub_router


my_trials_router = APIRouter()

# Include the components router
my_trials_router.include_router(component_router, prefix="/components")

# Include the data hub router
my_trials_router.include_router(data_hub_router, prefix="/data_hub")

# ------------------------------------------------
# My Trials APIs
# ------------------------------------------------

@my_trials_router.get("/list")
async def get_trials(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: Optional[str] = Query(None, description="Filter by trial ID"),
    status: Optional[List[str]] = Query(None, description="Filter by trial statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)"),
):
    """Get trials with optional filtering"""
    form = TrialListForm(
        user_id=user_context['user_id'],
        trial_id=trial_id,
        status=status,
        tags=tags,
        notes=notes,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir
        }
    )
    return await list_trials_handler(form, db_t)


@my_trials_router.get("/detail/{my_trials_id}")
async def get_trial_detail(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Get detailed information for a specific trial
    
    - **my_trials_id**: Trial ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = MyTrialsDetailForm(
        user_id=user_context['user_id'],
        my_trials_id=my_trials_id
    )
    
    return await get_trial_detail_handler(form, db_t)


@my_trials_router.put("/edit/{my_trials_id}")
async def edit_trial(
    edit_data: EditMyTrialsForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Edit comprehensive trial details
    
    - **my_trials_id**: Trial ID to edit
    - **edit_data**: Trial data to update (all trial fields)
    """
    
    # Ensure the my_trials_id from the path is used
    edit_data.my_trials_id = my_trials_id
    edit_data.user_id = user_context['user_id']
    
    return await edit_trial_handler(edit_data, db_t)


@my_trials_router.put("/update/{my_trials_id}")
async def update_trial(
    update_data: UpdateMyTrialsForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update simple trial fields (tags, status, notes)
    
    - **my_trials_id**: Trial ID to update
    - **update_data**: Trial data to update (tags, status, notes only)
    """
    
    # Ensure the my_trials_id from the path is used
    update_data.my_trials_id = my_trials_id
    update_data.user_id = user_context['user_id']
    
    return await update_trial_handler(update_data, db_t)



# ------------------------------------------------
# Agent Chat APIs (General - works for all deliverables)
# ------------------------------------------------

@my_trials_router.get("/chat/enter/{deliverable_id}/{section_id}")
async def enter_section_chat(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Enter section chat (content section or virtual section)"""
    form = EnterChatForm(
        user_id=user_context['user_id'],
        active_org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )
    
    return await handler_enter_chat(form, db_t)


@my_trials_router.get("/chat/history/{deliverable_id}/{section_id}")
async def get_conversations(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Get conversations for section"""
    form = GetConversationsForm(
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )
    
    return await handler_get_conversations(form, db_t)


@my_trials_router.post("/chat/start/{deliverable_id}/{section_id}")
async def start_conversation(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
    force_new: bool = True,
    title: Optional[str] = None,
    message_limit: Optional[int] = 50
):
    """Start a new conversation"""
    form = EnterChatForm(
        user_id=user_context['user_id'],
        active_org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        message_limit=message_limit,
        force_new=force_new,
        title=title
    )
    
    return await handler_enter_chat(form, db_t)



@my_trials_router.post("/chat/send/{conversation_id}")
async def send_message_post(
    user_context: CurrentUserContext,
    conversation_id: int,
    request_data: SendMessageForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Send a message - MODERNIZED with simplified parameters"""
    request_data.user_id = user_context['user_id']
    request_data.conversation_id = conversation_id
    
    return await handler_send_message(request_data, db_t)


@my_trials_router.post("/chat/messages/load-more")
async def load_more_messages(
    user_context: CurrentUserContext,
    request_data: LoadMoreMessagesForm,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Load more messages for a conversation (timestamp-based pagination)"""
    request_data.user_id = user_context['user_id']
    
    return await handler_load_more_messages(request_data, db_t)


@my_trials_router.get("/chat/detail/{deliverable_id}/{conversation_id}")
async def get_conversation_history(
    deliverable_id: int,
    conversation_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    limit: Optional[int] = 50,
    before_timestamp: Optional[str] = None,
    include_metadata: Optional[bool] = True
):
    """Get conversation history with timestamp-based pagination support"""
    form = GetConversationHistoryForm(
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        conversation_id=conversation_id,
        limit=limit,
        before_timestamp=before_timestamp,
        include_metadata=include_metadata
    )
    
    return await handler_get_conversation_history(form, db_t)


@my_trials_router.delete("/chat/delete/{deliverable_id}/{conversation_id}")
async def delete_conversation(
    deliverable_id: int,
    conversation_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Delete a conversation and all associated data"""
    form = DeleteConversationForm(
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        conversation_id=conversation_id
    )
    
    return await handler_delete_conversation(form, db_t)



@my_trials_router.get("/content/edit/{deliverable_id}/{section_id}/{content_version_id}")
async def edit_check_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Check if content is editable for a specific section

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


@my_trials_router.put("/content/update/{deliverable_id}/{section_id}/{content_version_id}")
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


@my_trials_router.put("/content/finish-edit/{deliverable_id}/{section_id}/{content_version_id}")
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


@my_trials_router.put("/content/lock-status/{deliverable_id}/{section_id}/{content_version_id}")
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


# ------------------------------------------------
# Section Comment APIs (General - works for all deliverables)
# ------------------------------------------------

@my_trials_router.post("/comments/add/{deliverable_id}/{section_id}/{content_version_id}")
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


@my_trials_router.post("/comments/reply/{deliverable_id}/{section_id}/{parent_comment_id}")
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


@my_trials_router.delete("/comments/delete/{deliverable_id}/{section_id}/{content_version_id}/{comment_id}")
async def delete_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: str,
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


@my_trials_router.get("/comments/detail/{deliverable_id}/{section_id}/{content_version_id}")
async def get_content_comments(
    user_context: CurrentUserContext,
    deliverable_id: str,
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


@my_trials_router.put("/comments/edit/{deliverable_id}/{section_id}/{content_version_id}/{comment_id}")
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


@my_trials_router.get("/feedback/detail/{deliverable_id}/{section_id}")
async def get_section_feedbacks(
    user_context: CurrentUserContext,
    deliverable_id: str,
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


@my_trials_router.patch("/feedback/update/{deliverable_id}/{section_id}/{feedback_id}")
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
    Edit a comment in a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to edit the comment in
    - **feedback_id**: Comment ID to edit
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.feedback_id = feedback_id

    return await update_feedback_handler(request_data, db_t)


@my_trials_router.delete("/feedback/delete/{deliverable_id}/{section_id}/{feedback_id}")
async def delete_section_feedback(
    user_context: CurrentUserContext,
    deliverable_id: str,
    section_id: int,
    feedback_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Delete a feedback from a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **feedback_id**: Comment ID to delete
    """

    request_data = DeleteSectionFeedbackForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        feedback_id=feedback_id
    )

    return await delete_feedback_handler(request_data, db_t)


# ------------------------------------------------
# Approval Workflow Management APIs (General - works for all deliverables)
# ------------------------------------------------

# TODO: Refactor to use MyTrialStage instead of deleted WorkflowStageInstance
# @my_trials_router.get("/workflow/detail/{deliverable_id}/{section_id}")
# async def get_workflow_details(
#     user_context: CurrentUserContext,
#     deliverable_id: int,
#     section_id: int,
#     db_m: WebsiteDB,
#     db_t: PortalDB
# ):
#     """
#     Get workflow details for a section
#
#     - **deliverable_id**: Deliverable ID
#     - **section_id**: Section ID within the deliverable
#     """
#     request_data = GetWorkflowDetailsForm(
#         user_id=user_context['user_id'],
#         org_id=user_context['active_org_id'],
#         deliverable_id=deliverable_id,
#         section_id=section_id
#     )
#
#     return await get_workflow_detail_handler(request_data, db_t)


# TODO: Refactor to use MyTrialStage instead of deleted WorkflowStage
# @my_trials_router.get("/workflow/event-logs/{deliverable_id}/{section_id}")
# async def get_section_event_logs(
#     user_context: CurrentUserContext,
#     deliverable_id: int,
#     section_id: int,
#     db_m: WebsiteDB,
#     db_t: PortalDB,
#     content_version_id: Optional[int] = Query(None, description="Search by content_version_id"),
# ):
#     """
#     Get workflow event logs for a section
#
#     - **deliverable_id**: Deliverable ID
#     - **section_id**: Section ID within the deliverable
#     - **content_version_id**: Content version ID within the section
#     """
#     
#     request_data = GetSectionEventLogs(
#         user_id=user_context['user_id'],
#         org_id=user_context['active_org_id'],
#         deliverable_id=deliverable_id,
#         section_id=section_id,
#         content_version_id=content_version_id
#     )
#
#     return await get_section_event_logs_handler(request_data, db_t)


# TODO: Refactor to use MyTrialStage instead of deleted WorkflowStageInstance, WorkflowDefinition, WorkflowStage
# @my_trials_router.put("/workflow/status-update/{deliverable_id}/{section_id}/{content_version_id}")
# async def update_workflow_status(
#     user_context: CurrentUserContext,
#     deliverable_id: int,
#     section_id: int,
#     content_version_id: int,
#     request_data: WorkflowStatusUpdateForm,
#     db_m: WebsiteDB,
#     db_t: PortalDB
# ):
#     """
#     Update workflow status for a section
#
#     - **deliverable_id**: Deliverable ID
#     - **section_id**: Section ID within the deliverable
#     - **content_version_id**: Content version ID to update status for
#     """
#     
#     request_data.user_id = user_context['user_id']
#     request_data.org_id = user_context['active_org_id']
#     request_data.deliverable_id = deliverable_id
#     request_data.section_id = section_id
#     request_data.content_version_id = content_version_id
#
#     return await update_workflow_status_handler(request_data, db_t)
