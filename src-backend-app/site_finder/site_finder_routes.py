import os
import json
import uuid
import asyncio
from typing import Annotated, Optional, AsyncGenerator, List

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, Cookie
from fastapi.responses import StreamingResponse, Response
from common.models.api_models import StandardResponse, ResponseStatus

# Set default TYPE for protocol routes
os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import CurrentUserContext, decode_token


# Import handlers
from site_finder.my_site_finder.handler_my_site_finder_get                      import handler as get_site_finder_handler, SiteFinderListForm
from site_finder.my_site_finder.handler_my_site_finder_edit                     import handler as edit_site_finder_handler, EditSiteFinderForm
from site_finder.my_site_finder.handler_my_site_finder_update                   import handler as update_site_finder_handler, UpdateSiteFinderForm
from site_finder.my_site_finder.handler_my_site_finder_detail                   import handler as detail_site_finder_handler, SiteFinderDetailForm


from site_finder.my_site_finder_sites.handler_site_finder_sites_get             import handler as get_site_finder_sites_handler, SiteFinderSitesListForm
from site_finder.my_site_finder_sites.handler_site_finder_sites_update          import handler as update_site_finder_sites_handler, UpdateSiteFinderSiteForm
from site_finder.my_site_finder_sites.handler_site_finder_sites_delete          import handler as delete_site_finder_sites_handler, DeleteSiteFinderSiteForm


from protocol.utils.utils_websocket                                             import websocket_manager, Message

site_finder_router = APIRouter()

# ------------------------------------------------
# Site Finder Management APIs
# ------------------------------------------------

@site_finder_router.get("/list")
async def get_site_finders(
    user_context: CurrentUserContext,
    db: DBSession,
    org_id: Optional[int] = Query(None, description="Filter by organization ID"),
    trial_id: Optional[str] = Query(None, description="Filter by trial ID"),
    status: Optional[List[str]] = Query(None, description="Filter by site finder statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get site finders with optional filtering and pagination"""
    form = SiteFinderListForm(
        user_id=user_context['user_id'],
        org_id=org_id or user_context['active_org_id'],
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
    return await get_site_finder_handler(form, db)


@site_finder_router.get("/detail/{site_finder_id}")
async def get_site_finder_detail(
    site_finder_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Get detailed information about a specific site finder"""
    form = SiteFinderDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        site_finder_id=site_finder_id
    )
    return await detail_site_finder_handler(form, db)


@site_finder_router.put("/edit/{site_finder_id}")
async def edit_site_finder(
    site_finder_id: int,
    edit_data: EditSiteFinderForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Edit a site finder with comprehensive updates including trial information

    - **org_id**: Organization ID
    - **site_finder_id**: Site Finder ID to edit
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

    edit_data.site_finder_id = site_finder_id
    edit_data.org_id = user_context['active_org_id']

    return await edit_site_finder_handler(edit_data, db)


@site_finder_router.patch("/update/{site_finder_id}")
async def update_site_finder(
    site_finder_id: int,
    update_data: UpdateSiteFinderForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update a site finder's tags, status, and/or notes
    
    - **org_id**: Organization ID
    - **site_finder_id**: Site Finder ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """
    # Set the org_id in the form if not already set
    update_data.site_finder_id = site_finder_id
    update_data.org_id = user_context['active_org_id']

    return await update_site_finder_handler(update_data, db)



# ------------------------------------------------
# Site Finder Sites Management APIs
# ------------------------------------------------

@site_finder_router.get("/sites/list/{site_finder_id}")
async def get_site_finder_sites(
    site_finder_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    status: Optional[List[str]] = Query(None, description="Filter by site statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    city: Optional[str] = Query(None, description="Filter by city"),
    state: Optional[str] = Query(None, description="Filter by state"),
    country: Optional[str] = Query(None, description="Filter by country"),
    conditions: Optional[List[str]] = Query(None, description="Filter by medical conditions", alias="conditions[]"),
    sponsors: Optional[List[str]] = Query(None, description="Filter by sponsors", alias="sponsors[]"),
    facility_name: Optional[str] = Query(None, description="Filter by facility name"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get sites for a specific site finder with filtering and pagination"""
    form = SiteFinderSitesListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        site_finder_id=site_finder_id,
        status=status,
        tags=tags,
        notes=notes,
        city=city,
        state=state,
        country=country,
        conditions=conditions,
        sponsors=sponsors,
        facility_name=facility_name,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir
        }
    )
    return await get_site_finder_sites_handler(form, db)


@site_finder_router.patch("/update/{site_finder_id}/{site_finder_site_id}")
async def update_site_finder_site(
    site_finder_id: int,
    site_finder_site_id: int,
    update_data: UpdateSiteFinderSiteForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update a site's tags, status, and/or notes

    - **org_id**: Organization ID
    - **site_finder_id**: Unique site finder ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """

    update_data.site_finder_id = site_finder_id
    update_data.site_finder_site_id = site_finder_site_id
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']

    return await update_site_finder_sites_handler(update_data, db)


@site_finder_router.delete("/delete/{site_finder_id}/{site_finder_site_id}")
async def delete_site_from_site_finder(
    site_finder_id: int,
    site_finder_site_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Delete a site from a site finder
    
    - **org_id**: Organization ID
    - **site_finder_id**: Site Finder ID
    - **site_finder_site_id**: Site Finder Site ID to delete
    """
    form = DeleteSiteFinderSiteForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        site_finder_id=site_finder_id,
        site_finder_site_id=site_finder_site_id
    )
    return await delete_site_finder_sites_handler(form, db)

