from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from typing import Annotated, Optional, AsyncGenerator, List
import os

# Set default TYPE for protocol routes
os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import get_current_user_id, get_optional_user_active_org_id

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

from protocol.sections.chat.handler_protocol_sections_create                    import ( handler_enter_section_chat, handler_get_conversations_for_section, handler_get_conversation_history,
                                                                                handler_start_conversation, handler_send_message, handler_send_message_stream)

# Import models
from common.models.protocol.chat_models import (EnterSectionChatForm, GetConversationsForSectionForm,  GetConversationHistoryForm, 
                                                StartConversationForm, SendMessageForm)


protocol_router = APIRouter()

UserID = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]

# ------------------------------------------------
# My Protocol APIs
# ------------------------------------------------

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

# ------------------------------------------------
# Protocol Team Management APIs
# ------------------------------------------------
@protocol_router.get("/team/{protocol_id}")
async def get_protocol_team_members(
    protocol_id: int,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """Get team members for a protocol"""
    form = GetTeamMembersForm(protocol_id=protocol_id)
    return await get_team_members_handler(form, db)


@protocol_router.post("/team/{protocol_id}/add")
async def add_protocol_team_members(
    protocol_id: int,
    team_data: AddTeamMembersForm,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """Add team members to a protocol"""
    # Override the protocol_id from the URL path
    team_data.protocol_id = protocol_id
    team_data.user_id = user_id
    team_data.org_id = active_org_id

    return await add_team_members_handler(team_data, db)


@protocol_router.put("/team/{protocol_id}/update")
async def add_protocol_team_members(
    protocol_id: int,
    team_data: UpdateTeamMembersForm,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """Add team members to a protocol"""
    # Override the protocol_id from the URL path
    team_data.protocol_id = protocol_id
    team_data.user_id = user_id
    team_data.org_id = active_org_id

    return await update_team_members_handler(team_data, db)


@protocol_router.put("/team/{protocol_id}/delete")
async def delete_protocol_team_members(
    protocol_id: int,
    team_data: DeleteTeamMembersForm,
    user_id: UserID,
    active_org_id: ActiveOrgId,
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
    user_id: UserID,
    active_org_id: ActiveOrgId,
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
    Edit a protocol section with comprehensive updates
    
    - **org_id**: Organization ID  
    - **protocol_id**: Protocol ID to edit
    - **section_id**: Section ID to edit
    """
    edit_data.protocol_id = protocol_id
    edit_data.section_id = section_id
    edit_data.org_id = active_org_id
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
    Delete a protocol section
    
    - **org_id**: Organization ID
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID to delete
    """
    form = DeleteSectionForm(
        protocol_id=protocol_id,
        section_id=section_id,
        org_id=org_id,
        user_id=user_id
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
    Update section members
    
    - **protocol_id**: Protocol ID
    - **section_id**: Section ID
    """
    update_data.protocol_id = protocol_id
    update_data.section_id = section_id
    update_data.org_id = active_org_id
    update_data.user_id = user_id
    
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
    """Enter section chat"""
    form = EnterSectionChatForm(
        user_id=user_id,
        org_id=active_org_id,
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
    """Get conversations for section"""
    form = GetConversationsForSectionForm(
        user_id=user_id,
        org_id=active_org_id,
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
    """Get conversation history"""
    form = GetConversationHistoryForm(
        user_id=user_id,
        conversation_id=conversation_id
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
    """Start a new conversation"""
    request_data.user_id = user_id
    request_data.org_id = active_org_id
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
    """Send a message"""
    request_data.user_id = user_id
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
    """Send a message with streaming response"""
    request_data.user_id = user_id
    request_data.conversation_id = conversation_id
    
    return await handler_send_message_stream(request_data, db)

