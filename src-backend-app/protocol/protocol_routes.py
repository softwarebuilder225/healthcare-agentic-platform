import os
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from typing import Annotated, Optional, AsyncGenerator, List

# Set default TYPE for protocol routes
os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import get_current_user_id, get_optional_user_active_org_id

# Import handlers
from protocol.my_protocols.handler_my_protocols_add                             import handler as add_protocol_handler, CreateProtocolForm
from protocol.my_protocols.handler_my_protocols_get                             import handler as get_protocols_handler, ProtocolListForm
from protocol.my_protocols.handler_my_protocols_delete                          import handler as delete_protocol_handler, DeleteProtocolForm
from protocol.my_protocols.handler_my_protocols_update                          import handler as update_protocol_handler, UpdateProtocolForm
from protocol.my_protocols.handler_my_protocols_detail                          import handler as get_protocol_detail_handler, ProtocolDetailForm
from protocol.my_protocols.handler_my_protocols_edit                            import handler as edit_protocol_handler, EditProtocolForm
from protocol.my_protocols.handler_my_protocols_manage_team                     import handler as manage_protocol_team_handler, ManageTeamMembersForm

from protocol.sections.initialize.handler_sections_initialiaze                  import handler as initialize_section_handler, InitializeSectionForm
from protocol.sections.operations.handler_protocol_section_get                  import handler as get_sections_handler, SectionListForm
from protocol.sections.operations.handler_protocol_section_delete               import handler as delete_section_handler, DeleteSectionForm
from protocol.sections.operations.handler_protocol_section_update               import handler as update_section_handler, UpdateSectionForm
from protocol.sections.operations.handler_protocol_section_detail               import handler as get_section_detail_handler, SectionDetailForm
from protocol.sections.operations.handler_protocol_section_edit                 import handler as edit_section_handler, EditSectionForm
from protocol.sections.workflow_stage_members.handler_sections_members_update   import handler as update_section_members_handler, UpdateWorkflowStageMembersForm

from protocol.sections.chat.handler_protocol_sections_create                    import ( handler_enter_section_chat, handler_get_conversations_for_section, handler_get_conversation_history,
                                                                                handler_start_conversation, handler_send_message, handler_send_message_stream)

from protocol.approval.comments.handler_comment_add                             import handler as add_comment_handler, AddSectionCommentForm
from protocol.approval.comments.handler_comment_reply_add                       import handler as add_reply_comment_handler, AddReplyCommentForm
from protocol.approval.comments.handler_comment_delete                          import handler as delete_comment_handler, DeleteSectionCommentForm
from protocol.approval.comments.handler_comment_details                         import handler as get_comment_detail_handler, GetContentCommentsForm
from protocol.approval.comments.handler_comment_edit                            import handler as edit_comment_handler, EditSectionCommentForm


from protocol.approval.contents.handler_content_add                             import handler as add_content_handler, CopyMessageToSectionForm
from protocol.approval.contents.handler_content_details                         import handler as get_content_handler, GetCurrentContentForm
from protocol.approval.contents.handler_content_update                          import handler as update_content_handler, UpdateSectionContentForm
from protocol.approval.contents.handler_lock_status_update                      import handler as update_content_lock_status_handler, LockUnlockContentForm

from protocol.approval.workflow.handler_workflow_event_logs                     import handler as get_section_event_logs_handler, GetSectionEventLogs
from protocol.approval.workflow.handler_workflow_status_updates                 import handler as update_workflow_status_handler, WorkflowStatusUpdateForm


# Import models
from common.models.protocol.chat_models import (EnterSectionChatForm, GetConversationsForSectionForm,  GetConversationHistoryForm, 
                                                StartConversationForm, SendMessageForm)


protocol_router = APIRouter()

UserID = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]

# ------------------------------------------------
# My Protocol APIs
# ------------------------------------------------
@protocol_router.post("/add")
async def add_protocol(
    protocol_data: CreateProtocolForm,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """Create a new protocol"""
    protocol_data.org_id = active_org_id
    return await add_protocol_handler(protocol_data, db)

@protocol_router.get("/list")
async def get_protocols(
    org_id: ActiveOrgId,
    user_id: UserID,
    db: DBSession,
    status: Optional[List[str]] = Query(None, description="Filter by protocol statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get protocols for an organization with optional filtering"""
    form = ProtocolListForm(
        user_id=user_id,
        org_id=org_id,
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
    return await get_protocols_handler(form, db)


@protocol_router.get("/detail/{protocol_id}")
async def get_protocol_detail(
    protocol_id: int,
    org_id: ActiveOrgId,
    user_id: UserID,
    db: DBSession
):
    """
    Get detailed information for a specific protocol
    
    - **org_id**: Organization ID
    - **protocol_id**: Protocol ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = ProtocolDetailForm(
        user_id=user_id,
        org_id=org_id,
        protocol_id=protocol_id
    )
    
    return await get_protocol_detail_handler(form, db)


@protocol_router.put("/update/{protocol_id}")
async def update_protocol(
    update_data: UpdateProtocolForm,
    protocol_id: int,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Update a protocol's tags, status, and/or notes
    
    - **org_id**: Organization ID
    - **protocol_id**: Protocol ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """
    update_data.protocol_id = protocol_id
    update_data.org_id = active_org_id
    
    return await update_protocol_handler(update_data, db)


@protocol_router.put("/edit/{protocol_id}")
async def edit_protocol(
    protocol_id: int,
    edit_data: EditProtocolForm,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Edit a protocol with comprehensive updates including trial information
    
    - **org_id**: Organization ID  
    - **protocol_id**: Protocol ID to edit
    - **trial_id**: Optional trial ID to update
    - **protocol_version_name**: Optional version name to update
    - **status**: Optional status to update
    - **tags**: Optional tags to update
    - **notes**: Optional notes to update
    - **trial_title**: Optional trial title to update
    - **conditions**: Optional conditions to update
    - **background_scientific**: Optional background to update
    - **trial_rationale**: Optional rationale to update
    - **trial_constraints**: Optional constraints to update
    - **target_demographic**: Optional demographic to update
    - **primary_indication**: Optional indication to update
    - **study_phase**: Optional study phase to update
    - **study_type**: Optional study type to update
    - **intervention_model**: Optional intervention model to update
    - **primary_purpose**: Optional primary purpose to update
    - **study_design**: Optional study design to update
    """

    edit_data.protocol_id = protocol_id
    edit_data.org_id = active_org_id
    
    return await edit_protocol_handler(edit_data, db)


@protocol_router.delete("/delete/{protocol_id}")
async def delete_protocol(
    protocol_id: int,
    org_id: ActiveOrgId,
    user_id: UserID,
    db: DBSession
):
    """
    Delete a protocol
    
    - **org_id**: Organization ID
    - **protocol_id**: Protocol ID to delete
    """
    form = DeleteProtocolForm(
        user_id=user_id,
        org_id=org_id,
        protocol_id=protocol_id
    )
    
    return await delete_protocol_handler(form, db)


@protocol_router.put("/manage_team/{protocol_id}")
async def manage_protocol_team_members(
    update_data: ManageTeamMembersForm,
    protocol_id: int,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Manage team members for a protocol

    - **org_id**: Organization ID
    - **protocol_id**: Protocol ID to update team members for
    - **team_members**: List of team members with user_id, role, can_edit, and can_manage_team
    """
    update_data.protocol_id = protocol_id
    update_data.org_id = active_org_id

    return await manage_protocol_team_handler(update_data, db)


# ------------------------------------------------
# Protocol Section APIs
# ------------------------------------------------
@protocol_router.post("/section/add")
async def add_protocol_section(
    section_data: InitializeSectionForm,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """Create a new protocol section"""
    section_data.org_id = active_org_id
    section_data.user_id = user_id
    return await initialize_section_handler(section_data, db)

@protocol_router.get("/section/list")
async def get_section_list(
    org_id: ActiveOrgId,
    user_id: UserID,
    protocol_id: int,
    db: DBSession,
    section_type: Optional[List[str]] = Query(None, description="Filter by section type", alias="section_type[]"),
    status: Optional[List[str]] = Query(None, description="Filter by protocol statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get protocols for an organization with optional filtering"""
    form = SectionListForm(
        user_id=user_id,
        org_id=org_id,
        protocol_id=protocol_id,
        section_type=section_type,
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
    return await get_sections_handler(form, db)


@protocol_router.get("/detail/{protocol_id}/{section_id}")
async def get_protocol_section_detail(
    protocol_id: int,
    section_id: int,
    org_id: ActiveOrgId,
    user_id: UserID,
    db: DBSession
):
    """
    Get detailed information for a specific protocol
    
    - **org_id**: Organization ID
    - **protocol_id**: Unique protocol ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = SectionDetailForm(
        user_id=user_id,
        org_id=org_id,
        protocol_id=protocol_id,
        section_id=section_id
    )
    
    return await get_section_detail_handler(form, db)


@protocol_router.put("/update/{protocol_id}/{section_id}")
async def update_protocol_section(
    update_data: UpdateSectionForm,
    protocol_id: int,
    section_id: int,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Update a protocol's tags, status, and/or notes
    
    - **org_id**: Organization ID
    - **protocol_id**: Unique protocol ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """
    update_data.protocol_id = protocol_id
    update_data.section_id = section_id
    update_data.org_id = active_org_id
    update_data.user_id = user_id
    
    return await update_section_handler(update_data, db)


@protocol_router.put("/edit/{protocol_id}/{section_id}")
async def edit_protocol_section(
    edit_data: EditSectionForm,
    protocol_id: int,
    section_id: int,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Edit a protocol section with full section information
    
    - **org_id**: Organization ID
    - **protocol_id**: Unique protocol ID to edit
    - **section_id**: Unique section ID to edit
    - **user_id**: User ID (from auth)
    - **section_title**: Optional section title to update
    - **section_type**: Optional section type to update
    - **status**: Optional status to update
    - **additional_background**: Optional background to update
    - **tags**: Optional tags to update
    - **notes**: Optional notes to update
    - **workflow_assignments**: Optional workflow assignments to update
    """

    edit_data.protocol_id = protocol_id
    edit_data.org_id = active_org_id
    edit_data.section_id = section_id
    edit_data.user_id = user_id
    
    return await edit_section_handler(edit_data, db)


@protocol_router.delete("/delete/{protocol_id}/{section_id}")
async def delete_protocol_section(
    protocol_id: int,
    section_id: int,
    org_id: ActiveOrgId,
    user_id: UserID,
    db: DBSession
):
    """
    Delete a protocol section by its unique ID

    - **org_id**: Organization ID
    - **protocol_id**: Unique protocol ID to delete
    - **section_id**: Unique section ID to delete
    - **user_id**: User ID (from auth)
    """
    # Create the form object with the request parameters
    form = DeleteSectionForm(
        user_id=user_id,
        org_id=org_id,
        protocol_id=protocol_id,
        section_id=section_id
    )

    return await delete_section_handler(form, db)

@protocol_router.put("/section/update-members/{protocol_id}/{section_id}")
async def update_section_members(
    update_data: UpdateWorkflowStageMembersForm,
    protocol_id: int,
    section_id: int,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Update workflow stage members for a protocol section
    
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID to update members for
    - **stage_updates**: List of stage updates with stage_id and member_ids
    
    Example request body:
    ```json
    {
        "stage_updates": [
            {"stage_id": 1, "member_ids": [1, 5]},
            {"stage_id": 2, "member_ids": [2, 4]},
            {"stage_id": 3, "member_ids": [1, 3]}
        ]
    }
    ```
    """
    update_data.user_id = user_id
    update_data.protocol_id = protocol_id
    update_data.section_id = section_id
    
    return await update_section_members_handler(update_data, db)

# ------------------------------------------------
# Agent Chat APIs
# ------------------------------------------------

@protocol_router.get("/chat/enter/{protocol_id}/{section_id}")
async def enter_section_chat(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    section_id: int,
    db: DBSession
):
    """
    Enter a section chat for a protocol
    
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    """
    form = EnterSectionChatForm(
        user_id=user_id,
        active_org_id=active_org_id,
        protocol_id=protocol_id,
        section_id=section_id
    )
    return await handler_enter_section_chat(form, db)


@protocol_router.get("/chat/history/{protocol_id}/{section_id}")
async def get_conversations(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: int,
    section_id: int,
    db: DBSession
):
    """
    Get conversation history for a protocol section
    
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    """
    form = GetConversationsForSectionForm(
        user_id=user_id,
        protocol_id=protocol_id,
        section_id=section_id
    )
    return await handler_get_conversations_for_section(form, db)


@protocol_router.get("/chat/detail/{conversation_id}")
async def get_conversation_history(
    protocol_id: int,
    conversation_id: str,
    user_id: UserID,
    db: DBSession
):
    """
    Get detailed conversation history
    
    - **conversation_id**: Conversation ID to retrieve history for
    """
    form = GetConversationHistoryForm(
        protocol_id=protocol_id,
        conversation_id=conversation_id,
        user_id=user_id
    )
    return await handler_get_conversation_history(form, db)


@protocol_router.post("/chat/start/{protocol_id}/{section_id}")
async def start_conversation(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    section_id: int,
    request_data: StartConversationForm,
    db: DBSession
):
    """
    Start a new conversation for a protocol section
    
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    """
    request_data.user_id = user_id
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    
    return await handler_start_conversation(request_data, db)


@protocol_router.post("/chat/send/{conversation_id}")
async def send_message(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    conversation_id: str,
    request_data: SendMessageForm,
    db: DBSession
):
    """
    Send a message in an existing conversation
    
    - **conversation_id**: Conversation ID to send message to
    - **section_id**: Section ID within the protocol
    """
    request_data.user_id = user_id
    request_data.active_org_id = active_org_id
    request_data.conversation_id = conversation_id

    return await handler_send_message(request_data, db)


@protocol_router.post("/chat/stream/{conversation_id}")
async def send_message_stream(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    conversation_id: int,
    request_data: SendMessageForm,
    db: DBSession
):
    """
    Send a message with streaming response
    
    - **conversation_id**: Conversation ID to send message to
    - **section_id**: Section ID within the protocol
    """
    request_data.user_id = user_id
    request_data.active_org_id = active_org_id
    request_data.conversation_id = conversation_id
    
    async def generate_response():
        async for chunk in handler_send_message_stream(request_data, db):
            yield chunk
    
    return StreamingResponse(generate_response(), media_type="text/plain")



# ------------------------------------------------
# Section Comment APIs
# ------------------------------------------------
@protocol_router.post("/comments/add")
async def add_section_comment(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    content_version_id: int,
    request_data: AddSectionCommentForm,
    db: DBSession
):
    """
    Add a comment to a protocol section

    - **content_version_id**: Content version ID to add the comment to
    """
    request_data.user_id = user_id
    request_data.org_id = active_org_id
    request_data.content_version_id = content_version_id

    return await add_comment_handler(request_data, db)


@protocol_router.post("/comments/reply")
async def add_reply_comment(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    parent_comment_id: int,
    request_data: AddReplyCommentForm,
    db: DBSession
):
    """
    Add a reply to an existing comment in a protocol section

    - **parent_comment_id**: Parent comment ID to reply to
    """
    request_data.user_id = user_id
    request_data.org_id = active_org_id
    request_data.parent_comment_id = parent_comment_id

    return await add_reply_comment_handler(request_data, db)


@protocol_router.delete("/comments/delete/{protocol_id}/{section_id}/{content_version_id}/{comment_id}")
async def delete_section_comment(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    section_id: int,
    content_version_id: int,
    comment_id: int,
    db: DBSession
):
    """
    Delete a comment from a protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID to delete the comment from
    - **comment_id**: Comment ID to delete
    """

    request_data = DeleteSectionCommentForm(
        user_id=user_id,
        org_id=active_org_id,
        protocol_id=protocol_id,
        section_id=section_id,
        content_version_id=content_version_id,
        comment_id=comment_id
    )

    return await delete_comment_handler(request_data, db)


@protocol_router.get("/comments/detail/{protocol_id}/{section_id}/{content_version_id}")
async def get_content_comments(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    section_id: int,
    content_version_id: int,
    db: DBSession
):
    """
    Get comments for a specific content version

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID to retrieve comments for
    """
    request_data = GetContentCommentsForm(
        org_id=active_org_id,
        protocol_id=protocol_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await get_comment_detail_handler(request_data, db)

@protocol_router.put("/comments/edit/{protocol_id}/{section_id}/{content_version_id}/{comment_id}")
async def edit_section_comment(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    section_id: int,
    content_version_id: int,
    comment_id: int,
    request_data: EditSectionCommentForm,
    db: DBSession
):
    """
    Edit a comment in a protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID to edit the comment in
    - **comment_id**: Comment ID to edit
    """
    request_data.user_id = user_id
    request_data.org_id = active_org_id
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id
    request_data.comment_id = comment_id

    return await edit_comment_handler(request_data, db)


# ------------------------------------------------
# Section Content Management APIs
# ------------------------------------------------
@protocol_router.post("/content/add")
async def add_section_content(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    message_id: int,
    request_data: CopyMessageToSectionForm,
    db: DBSession
):
    """
    Add content to a protocol section by copying from a chat message

    - **message_id**: Message ID to copy content from
    """

    request_data.user_id = user_id
    request_data.org_id = active_org_id
    request_data.message_id = message_id

    return await add_content_handler(request_data, db)

@protocol_router.get("/content/detail/{protocol_id}/{section_id}")
async def get_section_content(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: int,
    section_id: int,
    db: DBSession
):
    """
    Get current content details for a specific protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    """
    request_data = GetCurrentContentForm(
        org_id=active_org_id,
        protocol_id=protocol_id,
        section_id=section_id
    )

    return await get_content_handler(request_data, db)


@protocol_router.put("/content/update/{protocol_id}/{section_id}/{content_version_id}")
async def update_section_content(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: int,
    section_id: int,
    content_version_id: int,
    request_data: UpdateSectionContentForm,
    db: DBSession
):
    """
    Update content for a protocol section
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID to update
    """
    
    request_data.user_id = user_id
    request_data.org_id = active_org_id
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_content_handler(request_data, db)


@protocol_router.put("/content/lock-status/{protocol_id}/{section_id}/{content_version_id}")
async def update_content_lock_status(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: int,
    section_id: int,
    content_version_id: int,
    request_data: LockUnlockContentForm,
    db: DBSession
):
    """
    Update lock status for a protocol section content
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID to update lock status for
    """
    
    request_data.user_id = user_id
    request_data.org_id = active_org_id
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_content_lock_status_handler(request_data, db)


# ------------------------------------------------
# Approval Workflow Management APIs
# ------------------------------------------------
@protocol_router.get("/workflow/section-logs/{protocol_id}/{section_id}/{content_version_id}")
async def get_section_event_logs(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: int,
    section_id: int,
    content_version_id: int,
    db: DBSession
):
    """
    Get workflow event logs for a protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID within the section
    """
    
    request_data = GetSectionEventLogs(
        user_id=user_id,
        org_id=active_org_id,
        protocol_id=protocol_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await get_section_event_logs_handler(request_data, db)


@protocol_router.put("/workflow/status-update/{protocol_id}/{section_id}/{content_version_id}")
async def update_workflow_status(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: int,
    section_id: int,
    content_version_id: int,
    request_data: WorkflowStatusUpdateForm,
    db: DBSession
):
    """
    Update workflow status for a protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID to update status for
    """
    
    request_data.user_id = user_id
    request_data.org_id = active_org_id
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_workflow_status_handler(request_data, db)