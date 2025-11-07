import os
import json
import uuid
import asyncio
from typing import Annotated, Optional, AsyncGenerator, List

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, Cookie
from fastapi.responses import StreamingResponse, Response
from common.models.api_models import StandardResponse, ResponseStatus

# Set default TYPE for protocol routes
# os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import CurrentUserContext, decode_token

# Import handlers
from protocol.my_protocols.handler_my_protocols_get                             import handler as get_protocols_handler, ProtocolListForm
from protocol.my_protocols.handler_my_protocols_update                          import handler as update_protocol_handler, UpdateProtocolForm
from protocol.my_protocols.handler_my_protocols_detail                          import handler as get_protocol_detail_handler, ProtocolDetailForm
from protocol.my_protocols.handler_my_protocols_edit                            import handler as edit_protocol_handler, EditProtocolForm
from protocol.my_protocols.handler_my_protocols_team_get                        import handler as get_team_members_handler, GetTeamMembersForm
from protocol.my_protocols.handler_my_protocols_team_add                        import handler as add_team_members_handler, AddTeamMembersForm
from protocol.my_protocols.handler_my_protocols_team_update                     import handler as update_team_members_handler, UpdateTeamMembersForm
from protocol.my_protocols.handler_my_protocols_team_delete                     import handler as delete_team_members_handler, DeleteTeamMembersForm

from protocol.sections.initialize.handler_sections_initialiaze                  import handler as initialize_section_handler, InitializeSectionForm
from protocol.sections.operations.handler_protocol_section_get                  import handler as get_sections_handler, SectionListForm
from protocol.sections.operations.handler_protocol_section_delete               import handler as delete_section_handler, DeleteSectionForm
from protocol.sections.operations.handler_protocol_section_update               import handler as update_section_handler, UpdateSectionForm
from protocol.sections.operations.handler_protocol_section_detail               import handler as get_section_detail_handler, SectionDetailForm
from protocol.sections.operations.handler_protocol_section_edit                 import handler as edit_section_handler, EditSectionForm
from protocol.sections.workflow_stage_members.handler_sections_members_update   import handler as update_section_members_handler, UpdateWorkflowStageMembersForm
from protocol.sections.workflow_stage_instances.handler_workflow_stage_instance_update  import handler as update_workflow_stage_instance_handler, UpdateWorkflowStageInstanceForm

from protocol.sections.chat.handler_protocol_sections_chat                      import (
    handler_enter_section_chat, handler_get_conversations_for_section, handler_get_conversation_history,
    handler_send_message, handler_send_message_stream, handler_load_more_messages, handler_send_message_websocket,handler_send_message_websocket_tool,
    handler_delete_conversation
)

from protocol.approval.comments.handler_comment_add                             import handler as add_comment_handler, AddSectionCommentForm
from protocol.approval.comments.handler_comment_reply_add                       import handler as add_reply_comment_handler, AddReplyCommentForm
from protocol.approval.comments.handler_comment_delete                          import handler as delete_comment_handler, DeleteSectionCommentForm
from protocol.approval.comments.handler_comment_details                         import handler as get_comment_detail_handler, GetContentCommentsForm
from protocol.approval.comments.handler_comment_edit                            import handler as edit_comment_handler, EditSectionCommentForm

from protocol.approval.comments.handler_feedback_details                        import handler as get_feedback_detail_handler, GetSectionFeedbacksForm
from protocol.approval.comments.handler_feedback_update                         import handler as update_feedback_handler, UpdateSectionFeedbackForm
from protocol.approval.comments.handler_feedback_delete                         import handler as delete_feedback_handler, DeleteSectionFeedbackForm

from protocol.approval.contents.handler_content_add                             import handler as add_content_handler, CopyMessageToSectionForm
from protocol.approval.contents.handler_content_details                         import handler as get_content_handler, GetContentForm
from protocol.approval.contents.handler_content_update                          import handler as update_content_handler, UpdateSectionContentForm
from protocol.approval.contents.handler_lock_status_update                      import handler as update_content_lock_status_handler, LockUnlockContentForm
from protocol.approval.contents.handler_content_edit                            import handler as content_edit_handler, StartEditContentForm
from protocol.approval.contents.handler_content_edit_finish                     import handler as content_finish_edit_handler, FinishEditContentForm

from protocol.approval.workflow.handler_workflow_event_logs                     import handler as get_section_event_logs_handler, GetSectionEventLogs
from protocol.approval.workflow.handler_workflow_status_updates                 import handler as update_workflow_status_handler, WorkflowStatusUpdateForm
from protocol.approval.workflow.handler_workflow_details                        import handler as get_workflow_detail_handler, GetWorkflowDetailsForm


from protocol.knowledge_base.general.handler_knowledge_base_get                         import handler as get_knowledge_base_handler, GetKnowledgeBaseForm
from protocol.knowledge_base.general.handler_knowledge_base_update                      import handler as update_knowledge_base_handler, UpdateKnowledgeBaseForm
from protocol.knowledge_base.general.handler_knowledge_base_delete                      import handler as delete_knowledge_base_handler, DeleteKnowledgeBaseForm

from protocol.knowledge_base.research_agent.handler_knowledge_base_add                  import handler as add_knowledge_base_handler, AddAgentResultsToKBForm
from protocol.knowledge_base.research_agent.handler_protocol_research_agent_chat        import (handler_enter_protocol_research_agent_chat,
                                                                                        handler_get_research_agent_conversations_for_protocol,
                                                                                        handler_get_research_agent_conversation_history,
                                                                                        handler_research_agent_send_message)

from protocol.knowledge_base.research_agent.handler_knowledge_base_agent_results_get    import handler as get_kb_agent_results_handler, GetResearchAgentResultsForm
from protocol.knowledge_base.retrieve.handler_knowledge_base_smart_search               import handler as kb_smart_search_handler, GetRelevantResultsForm



from protocol.generate.handler_protocol_generate                                import handler as generate_protocol_handler, GenerateProtocolDocumentForm

from protocol.utils.utils_websocket                                             import websocket_manager, Message
# Import models
from common.models.protocol.chat_models                                         import (EnterSectionChatForm, GetConversationsForSectionForm,  GetConversationHistoryForm, 
                                                                                         SendMessageForm, LoadMoreMessagesForm, EnterResearchAgentChatForm, GetResearchAgentConversationsForm,
                                                                                         DeleteConversationForm)


protocol_router = APIRouter()

# ------------------------------------------------
# My Protocol APIs
# ------------------------------------------------

@protocol_router.get("/list")
async def get_protocols(
    user_context: CurrentUserContext,
    db: DBSession,
    trial_id: Optional[str] = Query(None, description="Filter by trial ID"),
    status: Optional[List[str]] = Query(None, description="Filter by protocol statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)"),
):
    """Get protocols for an organization with optional filtering"""
    form = ProtocolListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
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
    return await get_protocols_handler(form, db)


@protocol_router.get("/detail/{protocol_id}")
async def get_protocol_detail(
    protocol_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get detailed information for a specific protocol
    
    - **org_id**: Organization ID
    - **protocol_id**: Protocol ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = ProtocolDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id
    )
    
    return await get_protocol_detail_handler(form, db)


@protocol_router.put("/update/{protocol_id}")
async def update_protocol(
    update_data: UpdateProtocolForm,
    protocol_id: int,
    user_context: CurrentUserContext,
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
    update_data.org_id = user_context['active_org_id']
    
    return await update_protocol_handler(update_data, db)


@protocol_router.put("/edit/{protocol_id}")
async def edit_protocol(
    protocol_id: int,
    edit_data: EditProtocolForm,
    user_context: CurrentUserContext,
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
    - **trial_info**: Optional trial information to update
    """

    edit_data.protocol_id = protocol_id
    edit_data.org_id = user_context['active_org_id']
    
    return await edit_protocol_handler(edit_data, db)

# ------------------------------------------------
# Protocol Team Management APIs
# ------------------------------------------------
@protocol_router.get("/team/{protocol_id}")
async def get_protocol_team_members(
    protocol_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Get team members for a protocol"""
    form = GetTeamMembersForm(protocol_id=protocol_id)
    return await get_team_members_handler(form, db)


@protocol_router.post("/team/{protocol_id}/add")
async def add_protocol_team_members(
    protocol_id: int,
    team_data: AddTeamMembersForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Add team members to a protocol"""
    # Override the protocol_id from the URL path
    team_data.protocol_id = protocol_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = user_context['active_org_id']

    return await add_team_members_handler(team_data, db)


@protocol_router.put("/team/{protocol_id}/update")
async def add_protocol_team_members(
    protocol_id: int,
    team_data: UpdateTeamMembersForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Add team members to a protocol"""
    # Override the protocol_id from the URL path
    team_data.protocol_id = protocol_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = user_context['active_org_id']

    return await update_team_members_handler(team_data, db)


@protocol_router.put("/team/{protocol_id}/delete")
async def delete_protocol_team_members(
    protocol_id: int,
    team_data: DeleteTeamMembersForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Remove team members from a protocol"""
    # Override the protocol_id from the URL path
    team_data.protocol_id = protocol_id
    
    return await delete_team_members_handler(team_data, db)


@protocol_router.delete("/team/{protocol_id}/members/{user_id_to_delete}")
async def delete_single_protocol_team_member(
    protocol_id: int,
    user_id_to_delete: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Remove a single team member from a protocol"""
    form = DeleteTeamMembersForm(
        protocol_id=protocol_id,
        user_ids=[user_id_to_delete]
    )
    
    return await delete_team_members_handler(form, db)


# ------------------------------------------------
# Protocol Section APIs
# ------------------------------------------------
@protocol_router.post("/section/add")
async def add_protocol_section(
    section_data: InitializeSectionForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Create a new protocol section"""
    section_data.org_id = user_context['active_org_id']
    section_data.user_id = user_context['user_id']
    return await initialize_section_handler(section_data, db)

@protocol_router.get("/section/list")
async def get_section_list(
    user_context: CurrentUserContext,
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
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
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
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get detailed information for a specific protocol
    
    - **org_id**: Organization ID
    - **protocol_id**: Unique protocol ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = SectionDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id
    )
    
    return await get_section_detail_handler(form, db)


@protocol_router.put("/update/{protocol_id}/{section_id}")
async def update_protocol_section(
    update_data: UpdateSectionForm,
    protocol_id: int,
    section_id: int,
    user_context: CurrentUserContext,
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
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    
    return await update_section_handler(update_data, db)


@protocol_router.put("/edit/{protocol_id}/{section_id}")
async def edit_protocol_section(
    edit_data: EditSectionForm,
    protocol_id: int,
    section_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Edit a protocol section with comprehensive updates
    
    - **org_id**: Organization ID  
    - **protocol_id**: Protocol ID to edit
    - **section_id**: Section ID to edit
    """
    edit_data.protocol_id = protocol_id
    edit_data.section_id = section_id
    edit_data.org_id = user_context['active_org_id']
    edit_data.user_id = user_context['user_id']
    
    return await edit_section_handler(edit_data, db)


@protocol_router.delete("/delete/{protocol_id}/{section_id}")
async def delete_protocol_section(
    protocol_id: int,
    section_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Delete a protocol section
    
    - **org_id**: Organization ID
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID to delete
    """
    form = DeleteSectionForm(
        protocol_id=protocol_id,
        section_id=section_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id']
    )
    
    return await delete_section_handler(form, db)

@protocol_router.put("/section/update-members/{protocol_id}/{section_id}")
async def update_section_members(
    update_data: UpdateWorkflowStageMembersForm,
    protocol_id: int,
    section_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update section members
    
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID
    """
    update_data.protocol_id = protocol_id
    update_data.section_id = section_id
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    
    return await update_section_members_handler(update_data, db)


@protocol_router.put("/section/update-workflow-stage-instance/{protocol_id}/{section_id}/{workflow_stage_id}")
async def update_workflow_stage_instance(
    update_data: UpdateWorkflowStageInstanceForm,
    protocol_id: int,
    section_id: int,
    workflow_stage_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update workflow stage instance properties such as editability
    
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID
    - **workflow_stage_id**: Workflow Stage ID
    - **is_editable**: Boolean to set if the stage is editable
    """
    update_data.protocol_id = protocol_id
    update_data.section_id = section_id
    update_data.workflow_stage_id = workflow_stage_id
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    
    return await update_workflow_stage_instance_handler(update_data, db)

# ------------------------------------------------
# Agent Chat APIs
# ------------------------------------------------

@protocol_router.get("/chat/enter/{protocol_id}/{section_id}")
async def enter_section_chat(
    user_context: CurrentUserContext,
    protocol_id: str,
    section_id: int,
    db: DBSession
):
    """Enter section chat"""
    form = EnterSectionChatForm(
        user_id=user_context['user_id'],
        active_org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id
    )
    
    return await handler_enter_section_chat(form, db)


@protocol_router.get("/chat/history/{protocol_id}/{section_id}")
async def get_conversations(
    user_context: CurrentUserContext,
    protocol_id: int,
    section_id: int,
    db: DBSession
):
    """Get conversations for section"""
    form = GetConversationsForSectionForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id
    )
    
    return await handler_get_conversations_for_section(form, db)


@protocol_router.post("/chat/start/{protocol_id}/{section_id}")
async def start_conversation(
    user_context: CurrentUserContext,
    protocol_id: str,
    section_id: int,
    db: DBSession,
    force_new: bool = True,
    title: Optional[str] = None,
    message_limit: Optional[int] = 50
):
    """Start a new conversation"""
    form = EnterSectionChatForm(
        user_id=user_context['user_id'],
        active_org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id,
        message_limit=message_limit,
        force_new=force_new,
        title=title
    )
    
    return await handler_enter_section_chat(form, db)


@protocol_router.websocket("/{protocol_id}/ws")
async def send_message(
    protocol_id: int,
    websocket: WebSocket,
    db: DBSession,
    kitsa_access_token: Optional[str] = Cookie(None),
):
    """Send a message - MODERNIZED with simplified parameters"""
    connection_id = uuid.uuid4().hex
    
    try:
        # Connect the WebSocket
        await websocket_manager.connect(websocket, connection_id)

        if not kitsa_access_token:
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        current_user = decode_token(kitsa_access_token)

        if not current_user or not current_user.get('sub'):
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        # Listen for messages
        while True:
            # Receive message from client
            client_message = json.loads(await websocket.receive_text())

            if not isinstance(client_message.get('conversation_id'), int):
                await websocket_manager.send_message(
                    connection_id,
                    Message(
                        type='error',
                        message=f"Invalid conversation_id: {client_message.get('conversation_id')}"
                    )
                )
                continue

            form_data = SendMessageForm(
                protocol_id=protocol_id,
                conversation_id=client_message['conversation_id'],
                message=client_message.get('message'),
                user_id = current_user['sub']
            )

            # Process the message (this creates a background task)
            asyncio.create_task(handler_send_message_websocket(
                form_data, db,
                connection_id
            ))

    except WebSocketDisconnect:
        websocket_manager.disconnect(connection_id)
        print(f"Client {connection_id} disconnected")
        
    except Exception as e:
        print(f"Unexpected error in WebSocket connection {connection_id}: {e}")
        websocket_manager.disconnect(connection_id)
        await websocket.close()

@protocol_router.websocket("/{protocol_id}/ws/tool")
async def send_message(
    protocol_id: int,
    websocket: WebSocket,
    db: DBSession,
    kitsa_access_token: Optional[str] = Cookie(None),
):
    """Send a message - MODERNIZED with simplified parameters"""
    connection_id = uuid.uuid4().hex
    
    try:
        # Connect the WebSocket
        await websocket_manager.connect(websocket, connection_id)

        if not kitsa_access_token:
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        current_user = decode_token(kitsa_access_token)

        if not current_user or not current_user.get('sub'):
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        # Listen for messages
        while True:
            # Receive message from client
            client_message = json.loads(await websocket.receive_text())

            if not isinstance(client_message.get('conversation_id'), int):
                await websocket_manager.send_message(
                    connection_id,
                    Message(
                        type='error',
                        message=f"Invalid conversation_id: {client_message.get('conversation_id')}"
                    )
                )
                continue

            form_data = SendMessageForm(
                protocol_id=protocol_id,
                conversation_id=client_message['conversation_id'],
                message=client_message.get('message'),
                user_id = current_user['sub']
            )

            # Process the message (this creates a background task)
            # NOTE: We don't pass 'db' because the handler creates its own session
            # to avoid SQLAlchemy state errors when the parent session closes
            asyncio.create_task(handler_send_message_websocket_tool(
                form_data,
                connection_id
            ))

    except WebSocketDisconnect:
        websocket_manager.disconnect(connection_id)
        print(f"Client {connection_id} disconnected")
        
    except Exception as e:
        print(f"Unexpected error in WebSocket connection {connection_id}: {e}")
        websocket_manager.disconnect(connection_id)
        await websocket.close()


@protocol_router.post("/chat/send/{conversation_id}")
async def send_message(
    user_context: CurrentUserContext,
    conversation_id: int,
    request_data: SendMessageForm,
    db: DBSession
):
    """Send a message - MODERNIZED with simplified parameters"""
    request_data.user_id = user_context['user_id']
    request_data.conversation_id = conversation_id
    
    return await handler_send_message(request_data, db)


@protocol_router.post("/chat/stream/{conversation_id}")
async def send_message_stream(
    user_context: CurrentUserContext,
    conversation_id: int,
    request_data: SendMessageForm,
    db: DBSession
):
    """Send a message with streaming response - MODERNIZED"""
    request_data.user_id = user_context['user_id']
    request_data.conversation_id = conversation_id
    
    return await handler_send_message_stream(request_data, db)

@protocol_router.post("/chat/messages/load-more")
async def load_more_messages(
    user_context: CurrentUserContext,
    request_data: LoadMoreMessagesForm,
    db: DBSession
):
    """Load more messages for a conversation (timestamp-based pagination)"""
    request_data.user_id = user_context['user_id']
    
    return await handler_load_more_messages(request_data, db)

@protocol_router.get("/chat/detail/{protocol_id}/{conversation_id}")
async def get_conversation_history(
    protocol_id: int,
    conversation_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    limit: Optional[int] = 50,
    before_timestamp: Optional[str] = None,
    include_metadata: Optional[bool] = True
):
    """Get conversation history with timestamp-based pagination support"""
    form = GetConversationHistoryForm(
        user_id=user_context['user_id'],
        protocol_id=protocol_id,
        conversation_id=conversation_id,
        limit=limit,
        before_timestamp=before_timestamp,
        include_metadata=include_metadata
    )
    
    return await handler_get_conversation_history(form, db)


@protocol_router.delete("/chat/delete/{protocol_id}/{conversation_id}")
async def delete_conversation(
    protocol_id: int,
    conversation_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Delete a conversation and all associated data"""
    form = DeleteConversationForm(
        user_id=user_context['user_id'],
        protocol_id=protocol_id,
        conversation_id=conversation_id
    )
    
    return await handler_delete_conversation(form, db)

# ------------------------------------------------
# Section Content Management APIs
# ------------------------------------------------
@protocol_router.get("/content/detail/{protocol_id}/{section_id}")
async def get_section_content(
    user_context: CurrentUserContext,
    protocol_id: int,
    section_id: int,
    db: DBSession,
    content_version_id: Optional[int] = None,
):
    """
    Get current content details for a specific protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Optional content version ID to retrieve specific version, if not provided will return latest version
    """
    request_data = GetContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id,
        content_version_id= content_version_id
    )

    return await get_content_handler(request_data, db)

@protocol_router.get("/content/edit/{protocol_id}/{section_id}/{content_version_id}")
async def edit_check_content(
    user_context: CurrentUserContext,
    protocol_id: int,
    section_id: int,
    content_version_id: int,
    db: DBSession
):
    """
    Check if content is editable for a specific protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID within the section
    """
    request_data = StartEditContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await content_edit_handler(request_data, db)


@protocol_router.put("/content/update/{protocol_id}/{section_id}/{content_version_id}")
async def update_section_content(
    user_context: CurrentUserContext,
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
    
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_content_handler(request_data, db)


@protocol_router.put("/content/finish-edit/{protocol_id}/{section_id}/{content_version_id}")
async def finish_edit_content(
    user_context: CurrentUserContext,
    protocol_id: int,
    section_id: int,
    content_version_id: int,
    db: DBSession
):
    """
    Finish editing content for a specific protocol section (unlock content)

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID within the section
    """
    request_data = FinishEditContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await content_finish_edit_handler(request_data, db)


@protocol_router.put("/content/lock-status/{protocol_id}/{section_id}/{content_version_id}")
async def update_content_lock_status(
    user_context: CurrentUserContext,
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
    
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_content_lock_status_handler(request_data, db)

# ------------------------------------------------
# Section Comment APIs
# ------------------------------------------------
@protocol_router.post("/comments/add/{protocol_id}/{section_id}/{content_version_id}")
async def add_section_comment(
    user_context: CurrentUserContext,
    protocol_id: int,
    section_id: int,
    content_version_id: int,
    request_data: AddSectionCommentForm,
    db: DBSession
):
    """
    Add a comment to a protocol section
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID to add the comment to
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await add_comment_handler(request_data, db)


@protocol_router.post("/comments/reply/{protocol_id}/{section_id}/{parent_comment_id}")
async def add_reply_comment(
    user_context: CurrentUserContext,
    protocol_id: int,
    section_id: int,
    parent_comment_id: int,
    request_data: AddReplyCommentForm,
    db: DBSession
):
    """
    Add a reply to an existing comment in a protocol section

    - **parent_comment_id**: Parent comment ID to reply to
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.parent_comment_id = parent_comment_id

    return await add_reply_comment_handler(request_data, db)


@protocol_router.delete("/comments/delete/{protocol_id}/{section_id}/{content_version_id}/{comment_id}")
async def delete_section_comment(
    user_context: CurrentUserContext,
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
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id,
        content_version_id=content_version_id,
        comment_id=comment_id
    )

    return await delete_comment_handler(request_data, db)


@protocol_router.get("/comments/detail/{protocol_id}/{section_id}/{content_version_id}")
async def get_content_comments(
    user_context: CurrentUserContext,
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
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        protocol_id=protocol_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await get_comment_detail_handler(request_data, db)

@protocol_router.put("/comments/edit/{protocol_id}/{section_id}/{content_version_id}/{comment_id}")
async def edit_section_comment(
    user_context: CurrentUserContext,
    protocol_id: int,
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
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id
    request_data.comment_id = comment_id

    return await edit_comment_handler(request_data, db)


@protocol_router.get("/feedback/detail/{protocol_id}/{section_id}")
async def get_section_feedbacks(
    user_context: CurrentUserContext,
    protocol_id: str,
    section_id: int,
    db: DBSession
):
    """
    Get feedbacks for a specific protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    """
    request_data = GetSectionFeedbacksForm(
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        protocol_id=protocol_id,
        section_id=section_id
    )

    return await get_feedback_detail_handler(request_data, db)

@protocol_router.patch("/feedback/update/{protocol_id}/{section_id}/{feedback_id}")
async def updated_section_feedback(
    user_context: CurrentUserContext,
    protocol_id: int,
    section_id: int,
    feedback_id: int,
    request_data: UpdateSectionFeedbackForm,
    db: DBSession
):
    """
    Edit a comment in a protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID to edit the comment in
    - **feedback_id**: Comment ID to edit
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.feedback_id = feedback_id

    return await update_feedback_handler(request_data, db)

@protocol_router.delete("/feedback/delete/{protocol_id}/{section_id}/{feedback_id}")
async def delete_section_feedback(
    user_context: CurrentUserContext,
    protocol_id: str,
    section_id: int,
    feedback_id: int,
    db: DBSession
):
    """
    Delete a feedback from a protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **feedback_id**: Comment ID to delete
    """

    request_data = DeleteSectionFeedbackForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id,
        feedback_id=feedback_id
    )

    return await delete_feedback_handler(request_data, db)

# ------------------------------------------------
# Approval Workflow Management APIs
# ------------------------------------------------
@protocol_router.get("/workflow/detail/{protocol_id}/{section_id}")
async def get_workflow_details(
    user_context: CurrentUserContext,
    protocol_id: int,
    section_id: int,
    db: DBSession
):
    """
    Get workflow details for a protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    """
    request_data = GetWorkflowDetailsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id
    )

    return await get_workflow_detail_handler(request_data, db)


@protocol_router.get("/workflow/event-logs/{protocol_id}/{section_id}")
async def get_section_event_logs(
    user_context: CurrentUserContext,
    protocol_id: int,
    section_id: int,
    db: DBSession,
    content_version_id: Optional[int] = Query(None, description="Search by content_version_id"),
):
    """
    Get workflow event logs for a protocol section

    - **protocol_id**: Protocol ID
    - **section_id**: Section ID within the protocol
    - **content_version_id**: Content version ID within the section
    """
    
    request_data = GetSectionEventLogs(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await get_section_event_logs_handler(request_data, db)


@protocol_router.put("/workflow/status-update/{protocol_id}/{section_id}/{content_version_id}")
async def update_workflow_status(
    user_context: CurrentUserContext,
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
    
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_workflow_status_handler(request_data, db)




# ------------------------------------------------
# Knowledge Base Management APIs
# ------------------------------------------------
@protocol_router.get("/knowledge-base/protocol/{protocol_id}")
async def get_knowledge_base(
    user_context: CurrentUserContext,
    protocol_id: int,
    db: DBSession,
    document_name: Optional[str] = Query(None, description="Search in Document name"),
    source_type: Optional[str] = Query(None, description="Search in source type"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """
    Get the knowledge base entries for a given protocol.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **protocol_id**: ID of the protocol to fetch knowledge base for
    """
    request_data = GetKnowledgeBaseForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        document_name=document_name,
        source_type=source_type,
        tags=tags,
        notes=notes,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir
        }
    )

    return await get_knowledge_base_handler(request_data, db)


@protocol_router.get("/knowledge-base/agent-results/protocol/{protocol_id}/conversation/{conversation_id}")
async def get_knowledge_base_agent_results(
    user_context: CurrentUserContext,
    protocol_id: int,
    conversation_id: int,
    db: DBSession
):
    """
    Get the knowledge base agent results for a given research agent.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **protocol_id**: ID of the protocol to fetch results for
    - **conversation_id**: ID of the conversation associated with the research agent
    """
    request_data = GetResearchAgentResultsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        conversation_id=conversation_id
    )

    return await get_kb_agent_results_handler(request_data, db)


@protocol_router.post("/knowledge-base/search")
async def search_knowledge_base(
    user_context: CurrentUserContext,
    protocol_id: int,
    request_data: GetRelevantResultsForm,
    db: DBSession
):
    """
    Search the knowledge base for relevant results.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **protocol_id**: ID of the protocol to search within
    - **request_data**: Request data containing search parameters
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id

    return await kb_smart_search_handler(request_data, db)


@protocol_router.put("/knowledge-base/update/{protocol_id}/{knowledge_base_id}")
async def update_knowledge_base(
    user_context: CurrentUserContext,
    protocol_id: int,
    knowledge_base_id: int,
    request_data: UpdateKnowledgeBaseForm,
    db: DBSession
):
    """
    Update a knowledge base entry for a given protocol.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **protocol_id**: ID of the protocol to update knowledge base for
    - **knowledge_base_id**: ID of the knowledge base entry to update
    - **request_data**: Request data containing updated knowledge base information
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id
    request_data.knowledge_base_id = knowledge_base_id

    return await update_knowledge_base_handler(request_data, db)


@protocol_router.delete("/knowledge-base/delete/{protocol_id}/{knowledge_base_id}")
async def delete_knowledge_base(
    user_context: CurrentUserContext,
    protocol_id: int,
    knowledge_base_id: int,
    db: DBSession,
    permanent_delete: bool = Query(False, description="If True, permanently delete; if False, soft delete")
):
    """
    Delete a knowledge base entry for a given protocol.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **protocol_id**: ID of the protocol to delete knowledge base from
    - **knowledge_base_id**: ID of the knowledge base entry to delete
    - **permanent_delete**: If True, permanently delete the entry; if False, soft delete (default)
    """
    request_data = DeleteKnowledgeBaseForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        knowledge_base_id=knowledge_base_id,
        permanent_delete=permanent_delete
    )

    return await delete_knowledge_base_handler(request_data, db)


@protocol_router.post("/knowledge-base/add/{protocol_id}/conversation/{conversation_id}")
async def add_knowledge_base_entry(
    user_context: CurrentUserContext,
    protocol_id: int,
    conversation_id: int,
    request_data: AddAgentResultsToKBForm,
    db: DBSession
):
    """
    Add a new entry to the knowledge base from agent results.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **protocol_id**: ID of the protocol to add knowledge base entry to
    - **conversation_id**: ID of the conversation associated with the agent results
    - **request_data**: Request data containing knowledge base entry information
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.protocol_id = protocol_id
    request_data.conversation_id = conversation_id

    return await add_knowledge_base_handler(request_data, db)


@protocol_router.get("/knowledge-base/chat/enter/{protocol_id}")
async def enter_research_agent_chat(
    user_context: CurrentUserContext,
    protocol_id: str,
    db: DBSession
):
    """Enter knowledge base research agent chat"""
    form = EnterResearchAgentChatForm(
        user_id=user_context['user_id'],
        active_org_id=user_context['active_org_id'],
        protocol_id=protocol_id
    )

    return await handler_enter_protocol_research_agent_chat(form, db)


@protocol_router.get("/knowledge-base/chat/history/{protocol_id}")
async def get_research_agent_conversations(
    user_context: CurrentUserContext,
    protocol_id: int,
    db: DBSession
):
    """Get conversations for protocol knowledge base"""
    form = GetResearchAgentConversationsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        protocol_id=protocol_id
    )
    
    return await handler_get_research_agent_conversations_for_protocol(form, db)


@protocol_router.post("/knowledge-base/chat/start/{protocol_id}")
async def start_research_agent_conversation(
    user_context: CurrentUserContext,
    protocol_id: str,
    db: DBSession,
    force_new: bool = True,
    title: Optional[str] = None,
    message_limit: Optional[int] = 50
):
    """Start a new conversation for knowledge base research agent"""
    form = EnterResearchAgentChatForm(
        user_id=user_context['user_id'],
        active_org_id=user_context['active_org_id'],
        protocol_id=protocol_id,
        message_limit=message_limit,
        force_new=force_new,
        title=title
    )

    return await handler_enter_protocol_research_agent_chat(form, db)


@protocol_router.post("/knowledge-base/chat/send/{conversation_id}")
async def send_research_agent_message(
    user_context: CurrentUserContext,
    conversation_id: int,
    request_data: SendMessageForm,
    db: DBSession
):
    """Send a message - MODERNIZED with simplified parameters"""
    request_data.user_id = user_context['user_id']
    request_data.conversation_id = conversation_id

    return await handler_research_agent_send_message(request_data, db)


@protocol_router.websocket("/knowledge-base/{protocol_id}/ws")
async def send_message(
    protocol_id: int,
    websocket: WebSocket,
    db: DBSession,
    kitsa_access_token: Optional[str] = Cookie(None),
):
    """Send a message - MODERNIZED with simplified parameters"""
    connection_id = uuid.uuid4().hex
    
    try:
        # Connect the WebSocket
        await websocket_manager.connect(websocket, connection_id)

        if not kitsa_access_token:
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        current_user = decode_token(kitsa_access_token)

        if not current_user or not current_user.get('sub'):
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        # Listen for messages
        while True:
            # Receive message from client
            client_message = json.loads(await websocket.receive_text())

            if not isinstance(client_message.get('conversation_id'), int):
                await websocket_manager.send_message(
                    connection_id,
                    Message(
                        type='error',
                        message=f"Invalid conversation_id: {client_message.get('conversation_id')}"
                    )
                )
                continue

            form_data = SendMessageForm(
                protocol_id=protocol_id,
                conversation_id=client_message['conversation_id'],
                message=client_message.get('message'),
                user_id = current_user['sub']
            )

            # Process the message (this creates a background task)
            asyncio.create_task(handler_research_agent_send_message(
                form_data, db,
                connection_id
            ))

    except WebSocketDisconnect:
        websocket_manager.disconnect(connection_id)
        print(f"Client {connection_id} disconnected")
        
    except Exception as e:
        print(f"Unexpected error in WebSocket connection {connection_id}: {e}")
        websocket_manager.disconnect(connection_id)
        await websocket.close()


@protocol_router.get("/knowledge-base/chat/detail/{protocol_id}/{conversation_id}")
async def get_research_agent_conversation_history(
    protocol_id: int,
    conversation_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    limit: Optional[int] = 50,
    before_timestamp: Optional[str] = None,
    include_metadata: Optional[bool] = True
):
    """Get conversation history with timestamp-based pagination support"""
    form = GetConversationHistoryForm(
        user_id=user_context['user_id'],
        protocol_id=protocol_id,
        conversation_id=conversation_id,
        limit=limit,
        before_timestamp=before_timestamp,
        include_metadata=include_metadata
    )

    return await handler_get_research_agent_conversation_history(form, db)

# ------------------------------------------------
# Protocol Document Generation API
# ------------------------------------------------
@protocol_router.post("/generate/{protocol_id}")
async def generate_protocol_document(
    user_context: CurrentUserContext,
    protocol_id: int,
    db: DBSession,
    form: GenerateProtocolDocumentForm
):
    """Generate and return protocol document"""
    
    form.user_id = user_context['user_id']
    form.org_id = user_context['active_org_id']
    form.protocol_id = protocol_id
        

    return await generate_protocol_handler(form, db)