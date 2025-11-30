import os
from typing import Annotated, Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse, Response
from common.models.api_models import StandardResponse, ResponseStatus

# Set default TYPE for protocol routes
# os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import CurrentUserContext

# Import protocol-specific handlers
from my_trials._deliverable.protocol.my_protocols.handler_my_protocols_get                             import handler as get_protocols_handler, ProtocolListForm
from my_trials._deliverable.protocol.my_protocols.handler_my_protocols_update                          import handler as update_protocol_handler, UpdateProtocolForm
from my_trials._deliverable.protocol.my_protocols.handler_my_protocols_detail                          import handler as get_protocol_detail_handler, ProtocolDetailForm
from my_trials._deliverable.protocol.my_protocols.handler_my_protocols_edit                            import handler as edit_protocol_handler, EditProtocolForm
from my_trials._deliverable.protocol.my_protocols.handler_my_protocols_team_update                     import handler as update_team_members_handler, UpdateTeamMembersForm

# Import knowledge base handlers
from my_trials._deliverable.protocol.knowledge_base.general.handler_knowledge_base_get                         import handler as get_knowledge_base_handler, GetKnowledgeBaseForm
from my_trials._deliverable.protocol.knowledge_base.general.handler_knowledge_base_update                      import handler as update_knowledge_base_handler, UpdateKnowledgeBaseForm
from my_trials._deliverable.protocol.knowledge_base.general.handler_knowledge_base_delete                      import handler as delete_knowledge_base_handler, DeleteKnowledgeBaseForm

from my_trials._deliverable.protocol.knowledge_base.research_agent.handler_knowledge_base_add                  import handler as add_knowledge_base_handler, AddAgentResultsToKBForm
from my_trials._deliverable.protocol.knowledge_base.research_agent.handler_knowledge_base_agent_results_get    import handler as get_kb_agent_results_handler, GetResearchAgentResultsForm
from my_trials._deliverable.protocol.knowledge_base.retrieve.handler_knowledge_base_smart_search               import handler as kb_smart_search_handler, GetRelevantResultsForm

# Import document generation handler
from my_trials._deliverable.protocol.generate.handler_protocol_generate                                import handler as generate_protocol_handler, GenerateProtocolDocumentForm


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


@protocol_router.get("/detail/{deliverable_id}")
async def get_protocol_detail(
    deliverable_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get detailed information for a specific protocol
    
    - **org_id**: Organization ID
    - **deliverable_id**: Protocol deliverable ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = ProtocolDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id
    )
    
    return await get_protocol_detail_handler(form, db)


@protocol_router.put("/update/{deliverable_id}")
async def update_protocol(
    update_data: UpdateProtocolForm,
    deliverable_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update a protocol's tags, status, and/or notes
    
    - **org_id**: Organization ID
    - **deliverable_id**: Protocol deliverable ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """
    update_data.deliverable_id = deliverable_id
    update_data.org_id = user_context['active_org_id']
    
    return await update_protocol_handler(update_data, db)


@protocol_router.put("/edit/{deliverable_id}")
async def edit_protocol(
    deliverable_id: int,
    edit_data: EditProtocolForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Edit a protocol with comprehensive updates including trial information
    
    - **org_id**: Organization ID  
    - **deliverable_id**: Protocol deliverable ID to edit
    - **trial_id**: Optional trial ID to update
    - **protocol_version_name**: Optional version name to update
    - **status**: Optional status to update
    - **tags**: Optional tags to update
    - **notes**: Optional notes to update
    - **trial_title**: Optional trial title to update
    - **conditions**: Optional conditions to update
    - **trial_info**: Optional trial information to update
    """

    edit_data.deliverable_id = deliverable_id
    edit_data.org_id = user_context['active_org_id']
    
    return await edit_protocol_handler(edit_data, db)

# ------------------------------------------------
# Protocol Team Management APIs
# ------------------------------------------------
@protocol_router.put("/team/{deliverable_id}")
async def update_protocol_team_members(
    deliverable_id: int,
    team_data: UpdateTeamMembersForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Sync team members for a protocol - adds new, updates existing, removes unlisted"""
    # Override the trial_id from the URL path
    team_data.trial_id = deliverable_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = user_context['active_org_id']

    return await update_team_members_handler(team_data, db)


# ------------------------------------------------
# Knowledge Base Management APIs
# ------------------------------------------------
@protocol_router.get("/knowledge-base/protocol/{deliverable_id}")
async def get_knowledge_base(
    user_context: CurrentUserContext,
    deliverable_id: int,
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
    - **deliverable_id**: ID of the protocol to fetch knowledge base for
    """
    request_data = GetKnowledgeBaseForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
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


@protocol_router.get("/knowledge-base/agent-results/protocol/{deliverable_id}/conversation/{conversation_id}")
async def get_knowledge_base_agent_results(
    user_context: CurrentUserContext,
    deliverable_id: int,
    conversation_id: int,
    db: DBSession
):
    """
    Get the knowledge base agent results for a given research agent.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **deliverable_id**: ID of the protocol to fetch results for
    - **conversation_id**: ID of the conversation associated with the research agent
    """
    request_data = GetResearchAgentResultsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        conversation_id=conversation_id
    )

    return await get_kb_agent_results_handler(request_data, db)


@protocol_router.post("/knowledge-base/search")
async def search_knowledge_base(
    user_context: CurrentUserContext,
    deliverable_id: int,
    request_data: GetRelevantResultsForm,
    db: DBSession
):
    """
    Search the knowledge base for relevant results.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **deliverable_id**: ID of the protocol to search within
    - **request_data**: Request data containing search parameters
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id

    return await kb_smart_search_handler(request_data, db)


@protocol_router.put("/knowledge-base/update/{deliverable_id}/{knowledge_base_id}")
async def update_knowledge_base(
    user_context: CurrentUserContext,
    deliverable_id: int,
    knowledge_base_id: int,
    request_data: UpdateKnowledgeBaseForm,
    db: DBSession
):
    """
    Update a knowledge base entry for a given protocol.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **deliverable_id**: ID of the protocol to update knowledge base for
    - **knowledge_base_id**: ID of the knowledge base entry to update
    - **request_data**: Request data containing updated knowledge base information
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.knowledge_base_id = knowledge_base_id

    return await update_knowledge_base_handler(request_data, db)


@protocol_router.delete("/knowledge-base/delete/{deliverable_id}/{knowledge_base_id}")
async def delete_knowledge_base(
    user_context: CurrentUserContext,
    deliverable_id: int,
    knowledge_base_id: int,
    db: DBSession,
    permanent_delete: bool = Query(False, description="If True, permanently delete; if False, soft delete")
):
    """
    Delete a knowledge base entry for a given protocol.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **deliverable_id**: ID of the protocol to delete knowledge base from
    - **knowledge_base_id**: ID of the knowledge base entry to delete
    - **permanent_delete**: If True, permanently delete the entry; if False, soft delete (default)
    """
    request_data = DeleteKnowledgeBaseForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        knowledge_base_id=knowledge_base_id,
        permanent_delete=permanent_delete
    )

    return await delete_knowledge_base_handler(request_data, db)


@protocol_router.post("/knowledge-base/add/{deliverable_id}/conversation/{conversation_id}")
async def add_knowledge_base_entry(
    user_context: CurrentUserContext,
    deliverable_id: int,
    conversation_id: int,
    request_data: AddAgentResultsToKBForm,
    db: DBSession
):
    """
    Add a new entry to the knowledge base from agent results.

    - **user_id**: ID of the user making the request
    - **active_org_id**: ID of the active organization
    - **deliverable_id**: ID of the protocol to add knowledge base entry to
    - **conversation_id**: ID of the conversation associated with the agent results
    - **request_data**: Request data containing knowledge base entry information
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.conversation_id = conversation_id

    return await add_knowledge_base_handler(request_data, db)



# ------------------------------------------------
# Protocol Document Generation API
# ------------------------------------------------
@protocol_router.post("/generate/{deliverable_id}")
async def generate_protocol_document(
    user_context: CurrentUserContext,
    deliverable_id: int,
    db: DBSession,
    form: GenerateProtocolDocumentForm
):
    """Generate and return protocol document"""
    
    form.user_id = user_context['user_id']
    form.org_id = user_context['active_org_id']
    form.deliverable_id = deliverable_id
        

    return await generate_protocol_handler(form, db)