from typing     import Optional, List
from fastapi    import APIRouter, Query

from common.db.multi_db_dependencies    import WebsiteDB, PortalDB
from common.auth.dependencies           import CurrentUserContext


# Import handlers
from site_selection.dashboard.handler_site_selection_trial_list                         import handler as list_trials_handler, SiteSelectionTrialListForm
from site_selection.dashboard.handler_site_selection_trial_list                         import handler as list_trials_handler, SiteSelectionTrialListForm

from site_selection.my_site_selection.handler_my_site_selection_get                     import handler as get_site_selection_sites_handler, SiteSelectionSitesListForm
from site_selection.my_site_selection.handler_my_site_selection_update                  import handler as update_site_selection_sites_handler, UpdateSiteSelectionSiteForm
from site_selection.my_site_selection.handler_my_site_selection_delete                  import handler as delete_site_selection_sites_handler, DeleteSiteSelectionSitesForm
from site_selection.my_site_selection.handler_my_site_selection_add                     import handler as add_site_selection_sites_handler, AddSiteToSiteSelectionForm
from site_selection.my_site_selection.handler_my_site_selection_statistics              import handler as site_selection_statistics_handler, SiteSelectionStatisticsForm

from site_selection.site_feasibility.site_feasibility_activity_routes    import site_feasibility_activity_router
from site_selection.site_feasibility.site_feasibility_forms_routes       import site_feasibility_forms_router

site_selection_router = APIRouter()

# ------------------------------------------------
# Site Feasibility – Activity & Documents
# ------------------------------------------------
site_selection_router.include_router(site_feasibility_activity_router)

# ------------------------------------------------
# Site Feasibility – Forms
# ------------------------------------------------
site_selection_router.include_router(site_feasibility_forms_router)



def _is_kitsa_admin(user_context: dict) -> bool:
    """Return True when the caller is a Kitsa platform admin."""
    return (
        user_context.get("org_type") == "kitsa"
        and user_context.get("role") in ("admin", "superadmin")
    )


# ------------------------------------------------
# Dashboard
# ------------------------------------------------

@site_selection_router.get(
    "/dashboard/trials",
    summary="List Site Selection trials for current user",
    description=(
        "Returns all trials in which the authenticated user has at least VIEW access "
        "to the Site Selection module (directly, via a team, or through any child resource). "
        "Kitsa admins receive all trials that have a Site Selection module."
    ),
)
async def get_site_selection_trial_list(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    search: Optional[str] = Query(None, description="Search in trial title or display ID"),
    status: Optional[List[str]] = Query(None, alias="status[]", description="Filter by trial status"),
    tags: Optional[List[str]] = Query(None, alias="tags[]", description="Filter by tags"),
    page: int = Query(0, ge=0, description="Page number (0-based)"),
    limit: int = Query(20, gt=0, le=100, description="Results per page"),
    sort_by: str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction: asc | desc"),
):
    form = SiteSelectionTrialListForm(
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
        is_kitsa_admin=_is_kitsa_admin(user_context),
        search=search,
        status=status,
        tags=tags,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        },
    )
    return await list_trials_handler(form, db_t)

# ------------------------------------------------
# Site Selection Sites Management APIs
# ------------------------------------------------
@site_selection_router.post("/sites/add/{site_selection_id}")
async def add_site_to_site_selection(
    site_selection_id: int,
    add_data: AddSiteToSiteSelectionForm,
    user_context: CurrentUserContext,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
):
    """
    Add one or more sites to a site selection.

    - **site_selection_id**: Site Selection module ID (path)
    - **trial_id**: Trial ID (query)
    - **site_ids**: List of Site IDs to add (body)
    - **status**: Optional initial status for the sites (default: shortlisted)
    """
    add_data.trial_id = trial_id
    add_data.module_id = site_selection_id
    add_data.org_id = user_context['active_org_id']
    add_data.user_id = user_context['user_id']
    add_data.is_kitsa_admin = _is_kitsa_admin(user_context)

    return await add_site_selection_sites_handler(add_data, db_t)


@site_selection_router.get("/sites/list/{site_selection_id}")
async def get_site_selection_sites(
    site_selection_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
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
    """Get sites for a specific site selection with filtering and pagination"""
    form = SiteSelectionSitesListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        module_id=site_selection_id,
        is_kitsa_admin=_is_kitsa_admin(user_context),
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
    return await get_site_selection_sites_handler(form, db_t, db_m)


@site_selection_router.patch("/sites/update/{site_selection_id}/{site_selection_site_id}")
async def update_site_selection_site(
    site_selection_id: int,
    site_selection_site_id: int,
    update_data: UpdateSiteSelectionSiteForm,
    user_context: CurrentUserContext,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
):
    """
    Update a site's tags, status, and/or notes.

    - **site_selection_id**: Site Selection module ID (path)
    - **site_selection_site_id**: MySiteSelectionSites row ID to update (path)
    - **trial_id**: Trial ID (query)
    - **tags**: Optional list of tags to update
    - **status**: Optional site status to update (shortlisted, qualified, disqualified, in_progress, archived)
    - **notes**: Optional notes to update
    """
    update_data.trial_id = trial_id
    update_data.module_id = site_selection_id
    update_data.site_selection_site_id = site_selection_site_id
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    update_data.is_kitsa_admin = _is_kitsa_admin(user_context)

    return await update_site_selection_sites_handler(update_data, db_t)


@site_selection_router.delete("/sites/delete/{site_selection_id}")
async def delete_sites_from_site_selection(
    site_selection_id: int,
    delete_data: DeleteSiteSelectionSitesForm,
    user_context: CurrentUserContext,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
):
    """
    Delete one or more sites from a site selection.

    - **site_selection_id**: Site Selection module ID (path)
    - **trial_id**: Trial ID (query)
    - **site_selection_site_ids**: List of MySiteSelectionSites row IDs to delete (body)
    """
    delete_data.trial_id = trial_id
    delete_data.module_id = site_selection_id
    delete_data.org_id = user_context['active_org_id']
    delete_data.user_id = user_context['user_id']
    delete_data.is_kitsa_admin = _is_kitsa_admin(user_context)

    return await delete_site_selection_sites_handler(delete_data, db_t)


@site_selection_router.get("/statistics/{site_selection_id}")
async def get_site_selection_statistics(
    site_selection_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
):
    """
    Get statistics for a specific site selection.
    """
    form = SiteSelectionStatisticsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        module_id=site_selection_id,
        is_kitsa_admin=_is_kitsa_admin(user_context),
    )
    return await site_selection_statistics_handler(form, db_t)




