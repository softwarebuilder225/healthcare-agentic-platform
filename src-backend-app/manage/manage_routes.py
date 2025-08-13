from fastapi import APIRouter, Query, Depends
from typing import Dict, Any, List, Optional, Annotated


from common.db.dependencies     import DBSession
from common.auth.dependencies   import get_current_user_id, get_optional_user_active_org_id
from common.models.api_models   import StandardResponse, ResponseStatus


# Protocol Handlers
from manage.protocol.handler_my_protocols_add                                           import handler as add_protocol_handler, CreateProtocolForm
from manage.protocol.handler_my_protocols_delete                                        import handler as delete_protocol_handler, DeleteProtocolForm
from manage.protocol.handler_my_protocols_list                                          import handler as list_protocols_handler, ProtocolListForm

# Create router with prefix and tag
manage_router = APIRouter()

UserID          = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId     = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]



# ------------------------------------------------
# Protocol Management APIs
# ------------------------------------------------
@manage_router.post("/protocols/add")
async def add_protocol(
    protocol_data: CreateProtocolForm,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """Create a new protocol"""
    # Set the org_id in the form if not already set
    if not protocol_data.org_id:
        protocol_data.org_id = active_org_id
    
    return await add_protocol_handler(protocol_data, db)


@manage_router.delete("/protocols/delete/{protocol_id}")
async def delete_protocol(
    protocol_id: int,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """Delete a protocol by its ID"""
    form = DeleteProtocolForm(
        protocol_id=protocol_id,
        org_id=active_org_id,
        user_id=user_id
    )
    return await delete_protocol_handler(form, db)


@manage_router.get("/protocols/list")
async def list_protocols(
    user_id: UserID,
    active_org_id: ActiveOrgId,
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
        user_id=user_id,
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
