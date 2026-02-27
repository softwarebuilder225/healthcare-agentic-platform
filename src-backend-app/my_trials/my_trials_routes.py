import os
from typing import Annotated, Optional, List

from fastapi import APIRouter, Depends, Query
from common.models.api_models import StandardResponse, ResponseStatus

# Set default TYPE for my_trials routes
# os.environ.setdefault("TYPE", "portal")

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import CurrentUserContext, decode_token

# Import handlers
from my_trials.admin_dashboard.handler_my_trials_list import handler as list_trials_handler, TrialListForm
from my_trials.admin_dashboard.handler_my_trials_detail import handler as get_trial_detail_handler, MyTrialsDetailForm
from my_trials.admin_dashboard.handler_my_trials_edit import handler as edit_trial_handler, EditMyTrialsForm
from my_trials.admin_dashboard.handler_my_trials_update import handler as update_trial_handler, UpdateMyTrialsForm


# Import chat handlers
from my_trials.chat.handler_chat import (
    handler_enter_chat, handler_get_conversations, handler_get_conversation_history,
    handler_send_message, handler_load_more_messages, 
    handler_delete_conversation
)

# Import the approval router
from my_trials.approval.approval_routes import approval_router

# Import models
from common.models.my_trials.chat_models import (
    EnterChatForm, GetConversationsForm, GetConversationHistoryForm,
    SendMessageForm, LoadMoreMessagesForm, DeleteConversationForm
)

# Import the components router
from my_trials.admin_components.component_routes import component_router

# Import the data hub router
from my_trials.data_hub.data_hub_routes import data_hub_router

# Import the access router
from my_trials.access.access_routes import access_router


my_trials_router = APIRouter()

# Include the components router
my_trials_router.include_router(component_router, prefix="/components")

# Include the data hub router
my_trials_router.include_router(data_hub_router, prefix="/data_hub")

# Include the approval router
my_trials_router.include_router(approval_router, prefix="/approval")

# Include the access router
my_trials_router.include_router(access_router, prefix="/access")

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
        org_id=user_context['active_org_id'],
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
    request_data.org_id = user_context['active_org_id']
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
    request_data.org_id = user_context['active_org_id']
    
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
        org_id=user_context['active_org_id'],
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
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        conversation_id=conversation_id
    )
    
    return await handler_delete_conversation(form, db_t)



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
