import os
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from typing import Annotated, Optional, AsyncGenerator, List
import json

# Set default TYPE for protocol routes
os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import get_current_user_id, get_optional_user_active_org_id
from common.models.protocol.chat_models import StartConversationRequest, SendMessageRequest, GetConversationsRequest

# Import from utils for chat functionality
from protocol.utils.utils_chat import get_conversation_manager, ConversationManager

# Import protocol CRUD handlers
from protocol.my_protocols.handler_my_protocols_add import handler as add_protocol_handler, CreateProtocolForm
from protocol.my_protocols.handler_my_protocols_get import handler as get_protocols_handler, ProtocolListForm
from protocol.my_protocols.handler_my_protocols_delete import handler as delete_protocol_handler, DeleteProtocolForm
from protocol.my_protocols.handler_my_protocols_update import handler as update_protocol_handler, UpdateProtocolForm
from protocol.my_protocols.handler_my_protocols_detail import handler as get_protocol_detail_handler, ProtocolDetailForm
from protocol.my_protocols.handler_my_protocols_edit import handler as edit_protocol_handler, EditProtocolForm

protocol_router = APIRouter()

UserID = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]

# ===== PROTOCOL CRUD ROUTES =====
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


@protocol_router.get("/detail/{protocol_uq_id}")
async def get_protocol_detail(
    protocol_uq_id: str,
    org_id: ActiveOrgId,
    user_id: UserID,
    db: DBSession
):
    """
    Get detailed information for a specific protocol
    
    - **org_id**: Organization ID
    - **protocol_uq_id**: Unique protocol ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = ProtocolDetailForm(
        user_id=user_id,
        org_id=org_id,
        protocol_uq_id=protocol_uq_id
    )
    
    return await get_protocol_detail_handler(form, db)


@protocol_router.put("/update/{protocol_uq_id}")
async def update_protocol(
    update_data: UpdateProtocolForm,
    protocol_uq_id: str,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Update a protocol's tags, status, and/or notes
    
    - **org_id**: Organization ID
    - **protocol_uq_id**: Unique protocol ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """
    update_data.protocol_uq_id = protocol_uq_id
    update_data.org_id = active_org_id
    
    return await update_protocol_handler(update_data, db)


@protocol_router.put("/edit/{protocol_uq_id}")
async def edit_protocol(
    protocol_uq_id: str,
    edit_data: EditProtocolForm,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Edit a protocol with full trial information
    
    - **org_id**: Organization ID
    - **protocol_uq_id**: Unique protocol ID to edit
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

    edit_data.protocol_uq_id = protocol_uq_id
    edit_data.org_id = active_org_id
    
    return await edit_protocol_handler(edit_data, db)


@protocol_router.delete("/delete/{protocol_uq_id}")
async def delete_protocol(
    protocol_uq_id: str,
    org_id: ActiveOrgId,
    user_id: UserID,
    db: DBSession
):
    """
    Delete a protocol by its unique ID
    
    - **org_id**: Organization ID
    - **protocol_uq_id**: Unique protocol ID to delete
    """
    
    # Create the form object with the request parameters
    form = DeleteProtocolForm(
        user_id=user_id,
        org_id=org_id,
        protocol_uq_id=protocol_uq_id
    )
    
    return await delete_protocol_handler(form, db)



# ===== CHAT ROUTES =====
@protocol_router.post("/api/protocols/{protocol_id}/conversations")
async def start_conversation(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    request: StartConversationRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """Start a new conversation for a protocol section"""
    request.protocol_id = protocol_id
    request.user_id = user_id
    conversation_id = await manager.start_conversation(request)
    return {"conversation_id": conversation_id}

@protocol_router.post("/api/conversations/{conversation_id}/messages")
async def send_message(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    conversation_id: str,
    request: SendMessageRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """Send a message in a conversation"""
    request.conversation_id = conversation_id
    response = await manager.send_message(request)
    return response

@protocol_router.post("/api/conversations/{conversation_id}/messages/stream")
async def send_message_stream(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    conversation_id: str,
    request: SendMessageRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """Send a message with streaming response"""
    request.conversation_id = conversation_id
    
    async def generate_response() -> AsyncGenerator[str, None]:
        async for chunk in manager.send_message_streaming(request):
            yield f"data: {json.dumps(chunk)}\n\n"
    
    return StreamingResponse(
        generate_response(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        }
    )

@protocol_router.get("/api/conversations/{conversation_id}/history")
async def get_conversation_history(
    conversation_id: str,
    manager: ConversationManager = Depends(get_conversation_manager)
):
    """Get conversation history and current state"""
    return await manager.get_conversation_history(conversation_id)

@protocol_router.get("/api/conversations")
async def get_conversations(
    protocol_id: str,
    section_type: str,
    user_id: UserID,
    manager: ConversationManager = Depends(get_conversation_manager)
):
    """Get all conversations for a protocol and section type"""
    request = GetConversationsRequest(
        protocol_id=protocol_id,
        section_type=section_type,
        user_id=user_id
    )
    return await manager.get_conversations(request)

# ===== Development Routes (conditional) =====
from common.utils.config_settings import get_settings

settings = get_settings()

if settings.RUN_LOCAL:
    @protocol_router.post("/dev/start-conversation")
    async def dev_start_conversation(
        protocol_id: str,
        section_type: str,
        title: Optional[str] = None,
        user_id: int = 8,
        manager: ConversationManager = Depends(get_conversation_manager),
    ):
        """Development endpoint to start conversation without auth"""
        request = StartConversationRequest(
            protocol_id=protocol_id,
            section_type=section_type,
            title=title,
            user_id=user_id,
            model_id=2
        )
        
        conversation_id = await manager.start_conversation(request)
        return {
            "conversation_id": conversation_id,
            "protocol_id": protocol_id,
            "section_type": section_type,
            "user_id": user_id
        }

    @protocol_router.post("/dev/send-message")
    async def dev_send_message(
        conversation_id: str,
        protocol_id: str,
        message: str,
        model: str = "gpt-4",
        manager: ConversationManager = Depends(get_conversation_manager),
    ):
        """Development endpoint to send message without auth"""
        request = SendMessageRequest(
            protocol_id=protocol_id,
            conversation_id=conversation_id,
            message=message,
            model=model
        )
        
        response = await manager.send_message(request)
        return response

    @protocol_router.get("/dev/conversation/{conversation_id}/history")
    async def dev_get_conversation_history(
        conversation_id: str,
        manager: ConversationManager = Depends(get_conversation_manager)
    ):
        """Get conversation history for development testing"""
        return await manager.get_conversation_history(conversation_id)