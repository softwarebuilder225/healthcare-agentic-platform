from typing import Optional

from fastapi import APIRouter, Query

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import CurrentUserContext

# Import knowledge base handlers
from my_trials.knowledge_base.operations.handler_knowledge_base_list import handler as list_knowledge_base_handler, GetKnowledgeBaseForm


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
