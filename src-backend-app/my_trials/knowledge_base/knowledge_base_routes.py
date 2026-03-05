from typing import Optional, List

from fastapi import APIRouter, Query, BackgroundTasks

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import CurrentUserContext

# Import knowledge base handlers
from my_trials.knowledge_base.operations.handler_kb_operations_list     import handler as list_knowledge_base_handler, GetKnowledgeBaseForm
from my_trials.knowledge_base.operations.handler_kb_operations_delete   import handler as delete_knowledge_base_handler, DeleteKnowledgeBaseForm
from my_trials.knowledge_base.operations.handler_kb_operations_update   import handler as update_knowledge_base_handler, UpdateKnowledgeBaseForm
from my_trials.knowledge_base.ctgov.handler_kb_ctgov_add                import handler as ctgov_add_handler, AddCtgovToKBForm
from my_trials.knowledge_base.data_hub.handler_kb_datahub_add           import background_task as datahub_bg_task, AddDataHubToKBForm
from my_trials.knowledge_base.research_agent.handler_kb_research_agent_list import handler as research_agent_list_handler, GetResearchAgentResultsForm
from my_trials.knowledge_base.research_agent.handler_kb_research_agent_add  import background_task as research_agent_bg_task, AddResearchAgentToKBForm


knowledge_base_router = APIRouter()


# ================================================
# KNOWLEDGE BASE ROUTES
# ================================================

@knowledge_base_router.get("/list/{trial_id}")
async def list_knowledge_base(
    user_context: CurrentUserContext,
    trial_id: int,
    db_m: WebsiteDB,
    db_t: PortalDB,
    module_id: Optional[int] = Query(None, description="Optional module ID to filter by"),
    deliverable_id: Optional[int] = Query(None, description="Optional deliverable ID to filter by"),
    section_id: Optional[int] = Query(None, description="Optional section ID to filter by"),
    document_name: Optional[str] = Query(None, description="Search document title"),
    source_type: Optional[str] = Query(None, description="Filter by source type (research_agent, ctgov, data_hub)"),
    page: int = Query(0, ge=0, description="Page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    sort_by: str = Query("id", description="Sort by field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """
    Get knowledge base entries for a trial with optional filtering
    
    - **trial_id**: Trial ID (required)
    - **module_id**: Module ID to filter by (optional)
    - **deliverable_id**: Deliverable ID to filter by (optional)
    - **section_id**: Section ID to filter by (optional)
    - **document_name**: Search in document title (optional)
    - **source_type**: Filter by source type (optional)
    - **page**: Page number (default: 0)
    - **limit**: Items per page (default: 20, max: 100)
    - **sort_by**: Sort by field (default: id)
    - **sort_dir**: Sort direction (default: desc)
    """
    from common.models.api_models import PaginationRequest
    
    request_data = GetKnowledgeBaseForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        is_kitsa_admin=user_context.get('is_kitsa_admin', False),
        document_name=document_name,
        source_type=source_type,
        pagination=PaginationRequest(
            page=page,
            limit=limit,
            sort_by=sort_by,
            sort_dir=sort_dir
        )
    )

    return await list_knowledge_base_handler(request_data, db_t)


@knowledge_base_router.delete("/delete/{trial_id}/{kb_id}")
async def delete_knowledge_base(
    user_context: CurrentUserContext,
    trial_id: int,
    kb_id: int,
    db_t: PortalDB,
    module_id: Optional[int] = Query(None, description="Module ID (if module-level)"),
    deliverable_id: Optional[int] = Query(None, description="Deliverable ID (if deliverable-level)"),
    section_id: Optional[int] = Query(None, description="Section ID (if section-level)")
):
    """
    Delete a knowledge base association
    
    - **trial_id**: Trial ID (required)
    - **kb_id**: Knowledge Base ID to delete (required)
    - **module_id**: Module ID (optional, for module-level associations)
    - **deliverable_id**: Deliverable ID (optional, for deliverable-level associations)
    - **section_id**: Section ID (optional, for section-level associations)
    
    This removes the KB entry from the trial/module/deliverable/section context.
    The actual KB content remains in the system and can be re-associated later.
    
    Permission required: MEMBER access to the hierarchy level where the association exists.
    """
    request_data = DeleteKnowledgeBaseForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        kb_id=kb_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        is_kitsa_admin=user_context.get('is_kitsa_admin', False)
    )
    
    return await delete_knowledge_base_handler(request_data, db_t)


@knowledge_base_router.patch("/update/{trial_id}/{kb_id}")
async def update_knowledge_base(
    user_context: CurrentUserContext,
    trial_id: int,
    kb_id: int,
    db_t: PortalDB,
    module_id: Optional[int] = Query(None, description="Module ID (if module-level)"),
    deliverable_id: Optional[int] = Query(None, description="Deliverable ID (if deliverable-level)"),
    section_id: Optional[int] = Query(None, description="Section ID (if section-level)"),
    tags: Optional[str] = Query(None, description="Comma-separated tags (replaces existing)"),
    notes: Optional[str] = Query(None, description="Notes to set (replaces existing)")
):
    """
    Update tags and/or notes for a knowledge base association
    
    - **trial_id**: Trial ID (required)
    - **kb_id**: Knowledge Base ID to update (required)
    - **module_id**: Module ID (optional, for module-level associations)
    - **deliverable_id**: Deliverable ID (optional, for deliverable-level associations)
    - **section_id**: Section ID (optional, for section-level associations)
    - **tags**: Comma-separated tags (optional, replaces existing)
    - **notes**: Notes text (optional, replaces existing)
    
    This updates metadata at the association level (hierarchy-specific tags/notes).
    The actual KB content remains unchanged.
    
    Permission required: MEMBER access to the hierarchy level where the association exists.
    """
    # Parse tags from comma-separated string
    tags_list = None
    if tags is not None:
        tags_list = [tag.strip() for tag in tags.split(',') if tag.strip()]
    
    request_data = UpdateKnowledgeBaseForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        kb_id=kb_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        tags=tags_list,
        notes=notes,
        is_kitsa_admin=user_context.get('is_kitsa_admin', False)
    )
    
    return await update_knowledge_base_handler(request_data, db_t)


@knowledge_base_router.post("/ctgov/add")
async def add_ctgov_to_knowledge_base(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    nct_ids: List[str] = Query(..., description="List of NCT IDs to add"),
    trial_id: int = Query(..., description="Trial ID to associate with"),
    module_id: int = Query(..., description="Module ID to associate with"),
    deliverable_id: Optional[int] = Query(None, description="Deliverable ID (optional)"),
    section_id: Optional[int] = Query(None, description="Section ID (optional)")
):
    """
    Add CTGov trials to the knowledge base.

    - **nct_ids**: List of NCT IDs to process (e.g. NCT04280783)
    - **trial_id**: Trial ID to associate the KB entries with (required)
    - **module_id**: Module ID to associate the KB entries with (required)
    - **deliverable_id**: Deliverable ID for more granular association (optional)
    - **section_id**: Section ID for most granular association (optional)

    Reads trial data from ClinicalTrials.gov database, generates Bedrock embeddings,
    and stores in the knowledge base with deduplication.
    """
    request_data = AddCtgovToKBForm(
        nct_ids=nct_ids,
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        user_id=user_context['user_id']
    )
    return await ctgov_add_handler(request_data, db_t, db_m)


@knowledge_base_router.post("/data-hub/add", status_code=202)
async def add_datahub_to_knowledge_base(
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    data_hub_ids: List[int] = Query(..., description="List of MyTrialDataHub IDs to embed"),
    trial_id: int           = Query(..., description="Trial ID to associate with"),
    module_id: int          = Query(..., description="Module ID to associate with"),
    deliverable_id: Optional[int] = Query(None, description="Deliverable ID (optional)"),
    section_id:     Optional[int] = Query(None, description="Section ID (optional)")
):
    """
    Queue Data Hub documents for knowledge base ingestion (returns 202 immediately).

    Supports: plain text, HTML, PDF, Word (.docx), and image files.

    - **data_hub_ids**: IDs from my_trial_data_hub (multiple allowed)
    - **trial_id**: Trial hierarchy association (required)
    - **module_id**: Module hierarchy association (required)
    - **deliverable_id**: Deliverable-level association (optional)
    - **section_id**: Section-level association (optional)

    Processing runs in the background:
    - Files are downloaded from S3
    - Text is extracted and split into chunks (PDF image-only pages are rendered)
    - All Bedrock embeddings are computed in parallel
    - Results are stored in the knowledge base with deduplication
    """
    form = AddDataHubToKBForm(
        data_hub_ids=data_hub_ids,
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        user_id=user_context['user_id']
    )
    background_tasks.add_task(datahub_bg_task, form)
    return {
        "status": "queued",
        "message": f"Queued {len(data_hub_ids)} item(s) for knowledge base ingestion",
        "data_hub_ids": data_hub_ids,
    }


@knowledge_base_router.get("/research-agent/list")
async def list_research_agent_results(
    user_context: CurrentUserContext,
    db_t: PortalDB,
    conversation_id: int = Query(..., description="Conversation ID to fetch results for"),
    deliverable_id:  int = Query(..., description="Deliverable ID — must match the conversation; mismatches silently return no results"),
    section_id:      int = Query(..., description="Section ID — must match the conversation; mismatches silently return no results"),
):
    """
    List research agent results for a conversation.

    - **conversation_id**: Required
    - **deliverable_id**: Required — if it doesn't match the conversation, returns empty
    - **section_id**: Required — if it doesn't match the conversation, returns empty
    """
    request_data = GetResearchAgentResultsForm(
        conversation_id=conversation_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
    )
    return await research_agent_list_handler(request_data, db_t)


@knowledge_base_router.post("/research-agent/add", status_code=202)
async def add_research_agent_to_knowledge_base(
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    result_ids:      List[int]     = Query(..., description="List of KnowledgeBaseResearchAgentResults IDs to add"),
    trial_id:        int           = Query(..., description="Trial ID to associate with"),
    module_id:       int           = Query(..., description="Module ID to associate with"),
    deliverable_id:  Optional[int] = Query(None, description="Deliverable ID (optional)"),
    section_id:      Optional[int] = Query(None, description="Section ID (optional)"),
):
    """
    Queue research agent results for knowledge base ingestion (returns 202 immediately).

    - **result_ids**: IDs from kb_research_agent_results (multiple allowed)
    - **trial_id**: Trial hierarchy association (required)
    - **module_id**: Module hierarchy association (required)
    - **deliverable_id**: Deliverable-level association (optional)
    - **section_id**: Section-level association (optional)
    """
    form = AddResearchAgentToKBForm(
        result_ids=result_ids,
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        user_id=user_context['user_id'],
    )
    background_tasks.add_task(research_agent_bg_task, form)
    return {
        "status": "queued",
        "message": f"Queued {len(result_ids)} research agent result(s) for knowledge base ingestion",
        "result_ids": result_ids,
    }
