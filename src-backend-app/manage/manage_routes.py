from fastapi import APIRouter, Query
from typing import List, Optional


from common.db.dependencies     import DBSession
from common.auth.dependencies   import CurrentUserContext, KitsaAdminContext


# Protocol Handlers
from manage.protocol.handler_my_protocols_add                       import handler as add_protocol_handler, CreateProtocolForm
from manage.protocol.handler_my_protocols_delete                    import handler as delete_protocol_handler, DeleteProtocolForm
from manage.protocol.handler_my_protocols_list                      import handler as list_protocols_handler, ProtocolListForm

from my_trials.dashboard.handler_my_trials_edit import EditMyTrialsForm
from my_trials.protocol.my_protocols.handler_my_protocols_detail              import handler as get_protocol_detail_handler, ProtocolDetailForm
from my_trials.protocol.my_protocols.handler_my_protocols_edit                import handler as edit_protocol_handler, EditProtocolForm
from my_trials.protocol.my_protocols.handler_my_protocols_update              import handler as update_protocol_handler, UpdateProtocolForm
from my_trials.protocol.my_protocols.handler_my_protocols_team_get            import handler as get_team_members_handler, GetTeamMembersForm as GetProtocolTeamMembersForm
from my_trials.protocol.my_protocols.handler_my_protocols_team_add            import handler as add_team_members_handler, AddTeamMembersForm as AddProtocolTeamMembersForm
from my_trials.protocol.my_protocols.handler_my_protocols_team_update         import handler as update_team_members_handler, UpdateTeamMembersForm as UpdateProtocolTeamMembersForm
from my_trials.protocol.my_protocols.handler_my_protocols_team_delete         import handler as delete_team_members_handler, DeleteTeamMembersForm as DeleteProtocolTeamMembersForm

# Site Selection Handlers
from manage.site_selection.handler_my_site_selection_add                                import handler as add_site_selection_handler, CreateSiteSelectionForm
from manage.site_selection.handler_my_site_selection_delete                             import handler as delete_site_selection_handler, DeleteSiteSelectionForm
from manage.site_selection.handler_my_site_selection_list                               import handler as list_site_selection_handler, SiteSelectionListForm

from site_selection.my_site_selection.handler_my_site_selection_edit                    import handler as edit_site_selection_handler, EditSiteSelectionForm
from site_selection.my_site_selection.handler_my_site_selection_detail                  import handler as detail_site_selection_handler, SiteSelectionDetailForm
from site_selection.my_site_selection.handler_my_site_selection_update                  import handler as update_site_selection_handler, UpdateSiteSelectionForm
from site_selection.my_site_selection.handler_my_site_selection_team_get                import handler as get_site_selection_team_members_handler, GetTeamMembersForm as GetSiteSelectionTeamMembersForm
from site_selection.my_site_selection.handler_my_site_selection_team_add                import handler as add_site_selection_team_members_handler, AddTeamMembersForm as AddSiteSelectionTeamMembersForm
from site_selection.my_site_selection.handler_my_site_selection_team_update             import handler as update_site_selection_team_members_handler, UpdateTeamMembersForm as UpdateSiteSelectionTeamMembersForm
from site_selection.my_site_selection.handler_my_site_selection_team_delete             import handler as delete_site_selection_team_members_handler, DeleteTeamMembersForm as DeleteSiteSelectionTeamMembersForm

# My Trials Handlers
from manage.my_trials.handler_my_trials_add                                             import handler as add_my_trials_handler, CreateMyTrialsForm
from manage.my_trials.handler_my_trials_delete                                          import handler as delete_my_trials_handler, DeleteMyTrialsForm
from manage.my_trials.handler_my_trials_list                                            import handler as list_my_trials_handler, MyTrialsListForm
from manage.my_trials.handler_my_trials_edit                                            import handler as edit_trial_handler, EditMyTrialsForm
from manage.my_trials.handler_my_trials_update                                          import handler as update_trial_handler, UpdateMyTrialsForm
from manage.my_trials.handler_my_trials_detail                                          import handler as get_trial_detail_handler, MyTrialsDetailForm

# Create router with prefix and tag
manage_router = APIRouter()


# ------------------------------------------------
# Protocol Management APIs
# ------------------------------------------------
@manage_router.post("/protocols/add")
async def add_protocol(
    protocol_data: CreateProtocolForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Create a new protocol"""
    # Set the org_id in the form if not already set
    if not protocol_data.org_id:
        protocol_data.org_id = user_context['active_org_id']
    
    return await add_protocol_handler(protocol_data, db)


@manage_router.delete("/protocols/delete/{org_id}/{protocol_id}")
async def delete_protocol(
    org_id: int,
    protocol_id: int,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Delete a protocol by its ID"""
    form = DeleteProtocolForm(
        protocol_id=protocol_id,
        org_id=org_id,
        user_id=user_context['user_id']
    )
    return await delete_protocol_handler(form, db)


@manage_router.get("/protocols/list")
async def list_protocols(
    user_context: KitsaAdminContext,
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


@manage_router.get("/protocols/detail/{org_id}/{protocol_id}")
async def get_protocol_detail(
    org_id: int,
    protocol_id: int,
    user_context: KitsaAdminContext,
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
        org_id=org_id,
        protocol_id=protocol_id
    )
    
    return await get_protocol_detail_handler(form, db)


@manage_router.put("/protocols/edit/{org_id}/{protocol_id}")
async def edit_protocol(
    org_id: int,
    protocol_id: int,
    edit_data: EditProtocolForm,
    user_context: KitsaAdminContext,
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
    edit_data.org_id = org_id
    
    return await edit_protocol_handler(edit_data, db)


@manage_router.put("/protocols/update/{org_id}/{protocol_id}")
async def update_protocol(
    update_data: UpdateProtocolForm,
    org_id: int,
    protocol_id: int,
    user_context: KitsaAdminContext,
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
    update_data.org_id = org_id
    
    return await update_protocol_handler(update_data, db)


# ------------------------------------------------
# Protocol Team Management APIs
# ------------------------------------------------
@manage_router.get("/protocols/team/{org_id}/{protocol_id}")
async def get_protocol_team_members(
    org_id: int,
    protocol_id: int,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Get team members for a protocol"""
    form = GetProtocolTeamMembersForm(protocol_id=protocol_id)
    return await get_team_members_handler(form, db)


@manage_router.post("/protocols/team/{org_id}/{protocol_id}/add")
async def add_protocol_team_members(
    org_id: int,
    protocol_id: int,
    team_data: AddProtocolTeamMembersForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Add team members to a protocol"""
    # Override the protocol_id from the URL path
    team_data.protocol_id = protocol_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = org_id

    return await add_team_members_handler(team_data, db)


@manage_router.put("/protocols/team/{org_id}/{protocol_id}/update")
async def add_protocol_team_members(
    org_id: int,
    protocol_id: int,
    team_data: UpdateProtocolTeamMembersForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Add team members to a protocol"""
    # Override the protocol_id from the URL path
    team_data.protocol_id = protocol_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = org_id

    return await update_team_members_handler(team_data, db)


@manage_router.put("/protocols/team/{org_id}/{protocol_id}/delete")
async def delete_protocol_team_members(
    org_id: int,
    protocol_id: int,
    team_data: DeleteProtocolTeamMembersForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Remove team members from a protocol"""
    # Override the protocol_id from the URL path
    team_data.protocol_id = protocol_id
    
    return await delete_team_members_handler(team_data, db)


# ------------------------------------------------
# Site Selection Management APIs
# ------------------------------------------------
@manage_router.post("/site-selection/add")
async def add_site_selection(
    site_selection_data: CreateSiteSelectionForm,
    user_context: KitsaAdminContext,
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
    user_context: KitsaAdminContext,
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
    user_context: KitsaAdminContext,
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

@manage_router.get("/site-selection/detail/{org_id}/{site_selection_id}")
async def get_site_selection_detail(
    org_id: int,
    site_selection_id: int,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Get detailed information about a specific site selection"""
    form = SiteSelectionDetailForm(
        user_id=user_context['user_id'],
        org_id=org_id,
        site_selection_id=site_selection_id
    )
    return await detail_site_selection_handler(form, db)


@manage_router.put("/protocols/edit/{org_id}/{site_selection_id}")
async def edit_site_selection(
    org_id: int,
    site_selection_id: int,
    edit_data: EditSiteSelectionForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """
    Edit a site selection with comprehensive updates including trial information

    - **org_id**: Organization ID
    - **site_selection_id**: Site Selection ID to edit
    - **trial_id**: Optional trial ID to update
    - **protocol_version_name**: Optional version name to update
    - **status**: Optional status to update
    - **tags**: Optional tags to update
    - **notes**: Optional notes to update
    - **trial_title**: Optional trial title to update
    - **conditions**: Optional conditions to update
    - **trial_info**: Optional trial information to update
    """

    edit_data.site_selection_id = site_selection_id
    edit_data.org_id = org_id

    return await edit_site_selection_handler(edit_data, db)


@manage_router.patch("/site-selection/update/{org_id}/{site_selection_id}")
async def update_site_selection(
    org_id: int,
    site_selection_id: int,
    update_data: UpdateSiteSelectionForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """
    Update a site selection's tags, status, and/or notes
    
    - **org_id**: Organization ID
    - **site_selection_id**: Site Selection ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """
    # Set the org_id in the form if not already set
    update_data.site_selection_id = site_selection_id
    update_data.org_id = org_id

    return await update_site_selection_handler(update_data, db)


# ------------------------------------------------
# Site Selection Team Management APIs
# ------------------------------------------------
@manage_router.get("/site-selection/team/{org_id}/{site_selection_id}")
async def get_site_selection_team_members(
    org_id: int,
    site_selection_id: int,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Get team members for a site selection"""
    form = GetSiteSelectionTeamMembersForm(site_selection_id=site_selection_id)
    return await get_site_selection_team_members_handler(form, db)


@manage_router.post("/site-selection/team/{org_id}/{site_selection_id}/add")
async def add_site_selection_team_members(
    org_id: int,
    site_selection_id: int,
    team_data: AddSiteSelectionTeamMembersForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Add team members to a site selection"""
    # Override the site_selection_id from the URL path
    team_data.site_selection_id = site_selection_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = org_id

    return await add_site_selection_team_members_handler(team_data, db)

@manage_router.put("/site-selection/team/{org_id}/{site_selection_id}/update")
async def update_site_selection_team_members(
    org_id: int,
    site_selection_id: int,
    team_data: UpdateSiteSelectionTeamMembersForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Update team members for a site selection"""
    # Override the site_selection_id from the URL path
    team_data.site_selection_id = site_selection_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = org_id

    return await update_site_selection_team_members_handler(team_data, db)


@manage_router.put("/site-selection/team/{org_id}/{site_selection_id}/delete")
async def delete_site_selection_team_members(
    org_id: int,
    site_selection_id: int,
    team_data: DeleteSiteSelectionTeamMembersForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Remove team members from a site selection"""
    # Override the site_selection_id from the URL path
    team_data.site_selection_id = site_selection_id

    return await delete_site_selection_team_members_handler(team_data, db)


@manage_router.delete("/site-selection/team/{org_id}/{site_selection_id}/members/{user_id_to_delete}")
async def delete_single_site_selection_team_member(
    org_id: int,
    site_selection_id: int,
    user_id_to_delete: int,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Remove a single team member from a site selection"""
    form = DeleteSiteSelectionTeamMembersForm(
        site_selection_id=site_selection_id,
        user_ids=[user_id_to_delete]
    )
    
    return await delete_site_selection_team_members_handler(form, db)


# ------------------------------------------------
# My Trials Management APIs
# ------------------------------------------------
@manage_router.post("/my-trials/add")
async def add_my_trial(
    trial_data: CreateMyTrialsForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Create a new my trial"""
    # Set the org_id in the form if not already set
    if not trial_data.org_id:
        trial_data.org_id = user_context['active_org_id']
    
    return await add_my_trials_handler(trial_data, db)


@manage_router.delete("/my-trials/delete/{org_id}/{trial_id}")
async def delete_my_trial(
    org_id: int,
    trial_id: int,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """Delete a my_trial by its ID"""
    form = DeleteMyTrialsForm(
        trial_id=trial_id,
        org_id=org_id,
        user_id=user_context['user_id']
    )
    return await delete_my_trials_handler(form, db)


@manage_router.get("/my-trials/list")
async def list_my_trials(
    user_context: KitsaAdminContext,
    db: DBSession,
    org_id: Optional[int] = Query(None, description="Filter by organization ID"),
    trial_id: Optional[str] = Query(None, description="Filter by trial ID (exact match)"),
    status: Optional[List[str]] = Query(None, description="Filter by trial statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get my-trials with optional filtering and pagination"""
    form = MyTrialsListForm(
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
    return await list_my_trials_handler(form, db)


@manage_router.get("/my-trials/detail/{my_trials_id}")
async def get_trial_detail(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get detailed information for a specific trial
    
    - **my_trials_id**: Trial ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = MyTrialsDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id
    )
    
    return await get_trial_detail_handler(form, db)


@manage_router.put("/my-trials/edit/{my_trials_id}")
async def edit_trial(
    edit_data: EditMyTrialsForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Edit comprehensive trial details including trial info
    
    - **my_trials_id**: Trial ID to edit
    - **edit_data**: Trial data to update
    """
    
    # Ensure the my_trials_id from the path is used
    edit_data.my_trials_id = my_trials_id
    edit_data.user_id = user_context['user_id']
    edit_data.org_id = user_context['active_org_id']
    
    return await edit_trial_handler(edit_data, db)


@manage_router.put("/my-trials/update/{my_trials_id}")
async def update_trial(
    update_data: UpdateMyTrialsForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update simple trial fields (tags, status, notes)
    
    - **my_trials_id**: Trial ID to update
    - **update_data**: Trial data to update (tags, status, notes only)
    """
    
    # Ensure the my_trials_id from the path is used
    update_data.my_trials_id = my_trials_id
    update_data.user_id = user_context['user_id']
    update_data.org_id = user_context['active_org_id']
    
    return await update_trial_handler(update_data, db)
