from fastapi import APIRouter, Query
from typing import List, Optional


from common.db.dependencies     import DBSession
from common.auth.dependencies   import CurrentUserContext


# Protocol Handlers
from manage.protocol.handler_my_protocols_add                                           import handler as add_protocol_handler, CreateProtocolForm
from manage.protocol.handler_my_protocols_delete                                        import handler as delete_protocol_handler, DeleteProtocolForm
from manage.protocol.handler_my_protocols_list                                          import handler as list_protocols_handler, ProtocolListForm


# Site Selection Handlers
from manage.site_selection.handler_my_site_selection_add                                      import handler as add_site_selection_handler, CreateSiteSelectionForm
from manage.site_selection.handler_my_site_selection_delete                                   import handler as delete_site_selection_handler, DeleteSiteSelectionForm
from manage.site_selection.handler_my_site_selection_list                                     import handler as list_site_selection_handler, SiteSelectionListForm

# Create router with prefix and tag
manage_router = APIRouter()


# ------------------------------------------------
# Protocol Management APIs
# ------------------------------------------------
@manage_router.post("/protocols/add")
async def add_protocol(
    protocol_data: CreateProtocolForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Create a new protocol"""
    # Set the org_id in the form if not already set
    if not protocol_data.org_id:
        protocol_data.org_id = user_context['active_org_id']
    
    return await add_protocol_handler(protocol_data, db)


@manage_router.delete("/protocols/delete/{protocol_id}")
async def delete_protocol(
    protocol_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Delete a protocol by its ID"""
    form = DeleteProtocolForm(
        protocol_id=protocol_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id']
    )
    return await delete_protocol_handler(form, db)


@manage_router.get("/protocols/list")
async def list_protocols(
    user_context: CurrentUserContext,
    db: DBSession,
    org_id: Optional[int] = Query(None, description="Filter by organization ID"),
    trial_id: Optional[str] = Query(None, description="Filter by trial ID (exact match)"),
    status: Optional[List[str]] = Query(None, description="Filter by protocol statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get protocols with optional filtering and pagination"""
    form = ProtocolListForm(
        user_id=user_context['user_id'],
        org_id=org_id,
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
    return await list_protocols_handler(form, db)


# ------------------------------------------------
# Site Selection Management APIs
# ------------------------------------------------
@manage_router.post("/site-selection/add")
async def add_site_selection(
    site_selection_data: CreateSiteSelectionForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Create a new site selection"""
    # Set the org_id in the form if not already set
    if not site_selection_data.org_id:
        site_selection_data.org_id = user_context['active_org_id']
    
    return await add_site_selection_handler(site_selection_data, db)


@manage_router.delete("/site-selection/delete/{site_selection_id}")
async def delete_site_selection(
    site_selection_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Delete a site selection by its ID"""
    form = DeleteSiteSelectionForm(
        site_selection_id=site_selection_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id']
    )
    return await delete_site_selection_handler(form, db)


@manage_router.get("/site-selection/list")
async def list_site_selections(
    user_context: CurrentUserContext,
    db: DBSession,
    org_id: Optional[int] = Query(None, description="Filter by organization ID"),
    trial_id: Optional[str] = Query(None, description="Filter by trial ID (exact match)"),
    status: Optional[List[str]] = Query(None, description="Filter by site selection statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get site selections with optional filtering and pagination"""
    form = SiteSelectionListForm(
        user_id=user_context['user_id'],
        org_id=org_id,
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
    return await list_site_selection_handler(form, db)